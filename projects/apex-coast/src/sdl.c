// Native SDL2 boundary. The Mojo entry point owns the game loop and all drawing.
#include <SDL.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "joycon_state.h"

enum { WIDTH = 640, HEIGHT = 480, WORDS = WIDTH * HEIGHT, MAX_FRAMES = 12000 };
// Action flags shared with race.mojo. START confirms a menu and HOLD toggles pause.
enum { START = 1, RETRY = 2, HOLD = 4, QUIT = 8, MUTE = 16, LOST_INPUT = 32 };
static SDL_Window *window;
static SDL_Renderer *renderer;
static SDL_Texture *texture;
static SDL_GameController *pad;
static JoyCons pair;
static int focused = 1;
static SDL_AudioDeviceID device;
static Uint32 buffer[WORDS];
static double intervals[MAX_FRAMES];
static int count, peak_vertices;
static double last_time;
static Uint64 samples_queued;
static const char *capture;
static int offline;

extern int play(Uint32 *memory, int words, int gpu, int demo, int snapshot, int check);

static void try_controller(void) {
    for (int i = 0; i < SDL_NumJoysticks(); ++i) {
        joycon_add(&pair, i);
        if (joycon_find(&pair, SDL_JoystickGetDeviceInstanceID(i))) continue;
        if (!pad && SDL_IsGameController(i)) pad = SDL_GameControllerOpen(i);
    }
}

static int button(SDL_GameControllerButton id) {
    return pad && SDL_GameControllerGetButton(pad, id);
}

// Fixed-width snapshot shared with JoyInput in joycons.mojo.
typedef struct {
    int32_t lx, ly, rx, ry;
    uint32_t left, right, left_pressed, right_pressed;
} JoyInput;

int32_t sample_joycons(JoyInput *state) {
    *state = (JoyInput){
        pair.left.x, pair.left.y, pair.right.x, pair.right.y,
        pair.left.held, pair.right.held, pair.left.pressed, pair.right.pressed
    };
    pair.left.pressed = pair.right.pressed = 0;
    return (pair.left.handle ? 1 : 0) | (pair.right.handle ? 2 : 0);
}

int poll_controls(float axes[3]) {
    SDL_Event event;
    int flags = 0;
    while (SDL_PollEvent(&event)) {
        if (event.type == SDL_QUIT) flags |= QUIT;
        if (event.type == SDL_WINDOWEVENT) {
            if (event.window.event == SDL_WINDOWEVENT_FOCUS_LOST) focused = 0;
            if (event.window.event == SDL_WINDOWEVENT_FOCUS_GAINED) focused = 1;
        }
        if (joycon_event(&pair, &event, focused)) flags |= LOST_INPUT;
        if (event.type == SDL_CONTROLLERDEVICEADDED && !pad) try_controller();
        if (event.type == SDL_CONTROLLERDEVICEREMOVED && pad && !SDL_GameControllerGetAttached(pad)) {
            SDL_GameControllerClose(pad);
            pad = NULL;
            flags |= LOST_INPUT;
            try_controller();
        }
        if (!focused) continue;
        if (event.type == SDL_CONTROLLERBUTTONDOWN && pad &&
            event.cbutton.which == SDL_JoystickInstanceID(SDL_GameControllerGetJoystick(pad))) {
            switch (event.cbutton.button) {
                case SDL_CONTROLLER_BUTTON_A: flags |= START; break;
                case SDL_CONTROLLER_BUTTON_X: flags |= RETRY; break;
                case SDL_CONTROLLER_BUTTON_START: flags |= START | HOLD; break;
                case SDL_CONTROLLER_BUTTON_BACK: flags |= QUIT; break;
            }
        }
        if (event.type != SDL_KEYDOWN || event.key.repeat) continue;
        switch (event.key.keysym.scancode) {
            case SDL_SCANCODE_RETURN: case SDL_SCANCODE_KP_ENTER:
            case SDL_SCANCODE_UP: case SDL_SCANCODE_W: case SDL_SCANCODE_KP_8: flags |= START; break;
            case SDL_SCANCODE_R: case SDL_SCANCODE_KP_PLUS: flags |= RETRY; break;
            case SDL_SCANCODE_P: case SDL_SCANCODE_KP_5: flags |= HOLD; break;
            case SDL_SCANCODE_ESCAPE: case SDL_SCANCODE_KP_0: case SDL_SCANCODE_0: flags |= QUIT; break;
            case SDL_SCANCODE_M: flags |= MUTE; break;
            default: break;
        }
    }
    if (!focused || (flags & LOST_INPUT)) {
        joycon_clear(&pair.left);
        joycon_clear(&pair.right);
        axes[0] = axes[1] = axes[2] = 0;
        return flags & (LOST_INPUT | QUIT);
    }
    const Uint8 *keys = SDL_GetKeyboardState(NULL);
    int right = keys[SDL_SCANCODE_RIGHT] || keys[SDL_SCANCODE_D] || keys[SDL_SCANCODE_KP_6] ||
                button(SDL_CONTROLLER_BUTTON_DPAD_RIGHT);
    int left = keys[SDL_SCANCODE_LEFT] || keys[SDL_SCANCODE_A] || keys[SDL_SCANCODE_KP_4] ||
               button(SDL_CONTROLLER_BUTTON_DPAD_LEFT);
    axes[0] = (float)(right - left);
    axes[1] = keys[SDL_SCANCODE_UP] || keys[SDL_SCANCODE_W] || keys[SDL_SCANCODE_KP_8] ||
              button(SDL_CONTROLLER_BUTTON_A);
    axes[2] = keys[SDL_SCANCODE_DOWN] || keys[SDL_SCANCODE_S] || keys[SDL_SCANCODE_KP_2] ||
              keys[SDL_SCANCODE_SPACE] || button(SDL_CONTROLLER_BUTTON_B);
    if (pad) {
        int stick = SDL_GameControllerGetAxis(pad, SDL_CONTROLLER_AXIS_LEFTX);
        if (!right && !left && abs(stick) > 5000)
            axes[0] = (stick - (stick < 0 ? -5000 : 5000)) / 27768.f;
        if (!axes[1]) axes[1] = SDL_GameControllerGetAxis(pad, SDL_CONTROLLER_AXIS_TRIGGERRIGHT) / 32767.f;
        if (!axes[2]) axes[2] = SDL_GameControllerGetAxis(pad, SDL_CONTROLLER_AXIS_TRIGGERLEFT) / 32767.f;
    }
    return flags;
}

double seconds(void) {
    return (double)SDL_GetPerformanceCounter() / SDL_GetPerformanceFrequency();
}

int audio_needed(void) {
    return device ? 2400 - (int)SDL_GetQueuedAudioSize(device) / 2 : 0;
}

int queue_audio(const Sint16 *pcm, int samples) {
    if (SDL_QueueAudio(device, pcm, samples * 2)) return -1;
    samples_queued += samples;
    return 0;
}

int present(int vertices) {
    if (offline) {
        SDL_Surface *frame = SDL_CreateRGBSurfaceWithFormatFrom(
            buffer, WIDTH, HEIGHT, 32, WIDTH * 4, SDL_PIXELFORMAT_RGB888);
        if (!frame) return -1;
        int result = SDL_SaveBMP(frame, capture);
        SDL_FreeSurface(frame);
        return result;
    }
    if (SDL_RenderClear(renderer)) return -1;
    if (texture) {
        if (SDL_UpdateTexture(texture, NULL, buffer, WIDTH * 4) ||
            SDL_RenderCopy(renderer, texture, NULL, NULL)) return -1;
    } else {
        if (vertices > peak_vertices) peak_vertices = vertices;
        if (SDL_RenderGeometryRaw(renderer, NULL, (float *)buffer, 12,
                                  (SDL_Color *)(buffer + 2), 12, NULL, 0,
                                  vertices, NULL, 0, 0)) return -1;
    }
    if (capture) {
        int w, h;
        if (SDL_GetRendererOutputSize(renderer, &w, &h)) return -1;
        SDL_Surface *frame = SDL_CreateRGBSurfaceWithFormat(0, w, h, 32, SDL_PIXELFORMAT_RGB888);
        if (!frame) return -1;
        int result = SDL_RenderReadPixels(renderer, NULL, frame->format->format, frame->pixels, frame->pitch);
        if (!result) result = SDL_SaveBMP(frame, capture);
        SDL_FreeSurface(frame);
        if (result) return -1;
    }
    SDL_RenderPresent(renderer);
    double now = seconds();
    if (last_time && count < MAX_FRAMES) intervals[count++] = now - last_time;
    last_time = now;
    return 0;
}

static int compare(const void *a, const void *b) {
    double x = *(const double *)a, y = *(const double *)b;
    return (x > y) - (x < y);
}

static void stats(void) {
    if (!count) return;
    double total = 0;
    int slow = 0;
    for (int i = 0; i < count; ++i) {
        total += intervals[i];
        slow += intervals[i] > 1.0 / 30;
    }
    qsort(intervals, count, sizeof(double), compare);
    printf("intervals=%d seconds=%.3f fps=%.2f median_ms=%.2f p95_ms=%.2f worst_ms=%.2f "
           "over_33ms=%d peak_vertices=%d audio_samples=%llu\n",
           count, total, count / total, intervals[count / 2] * 1000,
           intervals[count * 95 / 100] * 1000, intervals[count - 1] * 1000,
           slow, peak_vertices, (unsigned long long)samples_queued);
}

static int open_display(int fullscreen, int gpu, int sound) {
#ifdef __linux__
    SDL_SetHint(SDL_HINT_JOYSTICK_HIDAPI, "0");
#endif
    if (SDL_Init(SDL_INIT_VIDEO | SDL_INIT_JOYSTICK | SDL_INIT_GAMECONTROLLER)) return -1;
    SDL_JoystickEventState(SDL_ENABLE);
    window = SDL_CreateWindow("Apex Coast", SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED,
                              544, 408, fullscreen ? SDL_WINDOW_FULLSCREEN_DESKTOP : SDL_WINDOW_RESIZABLE);
    if (!window) return -1;
    Uint32 flags = SDL_RENDERER_ACCELERATED | SDL_RENDERER_PRESENTVSYNC;
    renderer = SDL_CreateRenderer(window, -1, flags);
    if (!renderer && !gpu) renderer = SDL_CreateRenderer(window, -1, SDL_RENDERER_SOFTWARE);
    if (!renderer || SDL_RenderSetLogicalSize(renderer, WIDTH, HEIGHT)) return -1;
    if (!gpu) {
        texture = SDL_CreateTexture(renderer, SDL_PIXELFORMAT_RGB888, SDL_TEXTUREACCESS_STREAMING, WIDTH, HEIGHT);
        if (!texture) return -1;
    }
    if (fullscreen) SDL_ShowCursor(SDL_DISABLE);
    SDL_RendererInfo info;
    if (SDL_GetRendererInfo(renderer, &info)) return -1;
    printf("renderer=%s raster=%s\n", info.name, gpu ? "SDL geometry" : "Mojo CPU");
    try_controller();
    printf("Joy-Con left=%s right=%s\n", pair.left.handle ? "ready" : "absent",
           pair.right.handle ? "ready" : "absent");
    fflush(stdout);
    if (sound) {
        SDL_AudioSpec spec = {0};
        spec.freq = 48000;
        spec.channels = 1;
        spec.samples = 512;
        spec.format = AUDIO_S16SYS;
        if (!SDL_InitSubSystem(SDL_INIT_AUDIO))
            device = SDL_OpenAudioDevice(NULL, 0, &spec, NULL, 0);
        if (device) SDL_PauseAudioDevice(device, 0);
        else fprintf(stderr, "Audio unavailable: %s\n", SDL_GetError());
    }
    return 0;
}

int main(int argc, char **argv) {
    int gpu = 0, demo = 0, fullscreen = 1, tick = -1, check = 0, sound = 1;
    for (int i = 1; i < argc; ++i) {
        if (!strcmp(argv[i], "--gpu")) gpu = 1;
        else if (!strcmp(argv[i], "--fullscreen")) fullscreen = 1;
        else if (!strcmp(argv[i], "--windowed")) fullscreen = 0;
        else if (!strcmp(argv[i], "--demo")) demo = 1;
        else if (!strcmp(argv[i], "--check")) check = 1;
        else if (!strcmp(argv[i], "--silent")) sound = 0;
        else if (!strcmp(argv[i], "--snapshot") && i + 2 < argc) {
            char *end;
            long value = strtol(argv[++i], &end, 10);
            if (!*argv[i] || *end || value < 0 || value > 12000) return 64;
            tick = (int)value;
            capture = argv[++i];
        } else {
            fprintf(stderr, "Usage: apex-coast [--fullscreen|--windowed] [--gpu] [--silent] [--demo] "
                            "[--snapshot TICK FILE.bmp] [--check]\n");
            return 64;
        }
    }
    offline = check || (capture && !gpu);
    int result = -1;
    if (offline || !open_display(fullscreen, gpu, sound && !capture))
        result = play(buffer, WORDS, gpu, demo, tick, check);
    if (result < 0) fprintf(stderr, "SDL error: %s\n", SDL_GetError());
    if (check && result > 0) fprintf(stderr, "Game check failed at step %d\n", result);
    stats();
    if (device) SDL_CloseAudioDevice(device);
    joycon_close(&pair.left);
    joycon_close(&pair.right);
    if (pad) SDL_GameControllerClose(pad);
    if (texture) SDL_DestroyTexture(texture);
    if (renderer) SDL_DestroyRenderer(renderer);
    if (window) SDL_DestroyWindow(window);
    SDL_Quit();
    return result < 0 ? 1 : result;
}
