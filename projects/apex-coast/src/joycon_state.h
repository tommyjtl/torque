/* Original Joy-Cons on Linux hid-generic, exposed through SDL2's joystick API.
 * The game owns SDL initialization, the event loop and the simulation clock.
 * Include this file from one platform translation unit. */
#ifndef TORQUE_JOYCON_STATE_H
#define TORQUE_JOYCON_STATE_H

#include <SDL.h>
#include <stdint.h>

typedef struct {
    SDL_Joystick *handle;
    SDL_JoystickID id;
    int32_t x, y;          /* upright, right/down positive */
    uint32_t held;         /* bit i = raw SDL button i */
    uint32_t pressed;      /* latched until the next simulation step */
} JoyConHalf;

typedef struct {
    JoyConHalf left, right;
} JoyCons;

static inline void joycon_clear(JoyConHalf *half) {
    half->x = half->y = 0;
    half->held = half->pressed = 0;
}

static inline void joycon_close(JoyConHalf *half) {
    if (half->handle)
        SDL_JoystickClose(half->handle);
    *half = (JoyConHalf){0};
}

static inline void joycon_add(JoyCons *pads, int index) {
    if (SDL_JoystickGetDeviceVendor(index) != 0x057e)
        return;
    Uint16 product = SDL_JoystickGetDeviceProduct(index);
    if (product != 0x2006 && product != 0x2007)
        return;
    JoyConHalf *half = product == 0x2006 ? &pads->left : &pads->right;
    if (half->handle)
        return;
    SDL_Joystick *joy = SDL_JoystickOpen(index);
    if (!joy)
        return;
    /* A remapped or native driver needs its own mapping. */
    SDL_JoystickID id = SDL_JoystickInstanceID(joy);
    if (id < 0 || SDL_JoystickGetVendor(joy) != 0x057e ||
        SDL_JoystickGetProduct(joy) != product ||
        SDL_JoystickNumButtons(joy) != 16 || SDL_JoystickNumHats(joy) != 1) {
        SDL_JoystickClose(joy);
        return;
    }
    *half = (JoyConHalf){.handle = joy, .id = id};
}

static inline JoyConHalf *joycon_find(JoyCons *pads, SDL_JoystickID id) {
    if (pads->left.handle && pads->left.id == id)
        return &pads->left;
    if (pads->right.handle && pads->right.id == id)
        return &pads->right;
    return NULL;
}

/* Returns 1 if an active half disappeared or the window lost focus.
 * Keep handling the game's other events, including keyboard and quit. */
static inline int joycon_event(JoyCons *pads, const SDL_Event *event, int focused) {
    JoyConHalf *half;
    switch (event->type) {
    case SDL_JOYDEVICEADDED:
        joycon_add(pads, event->jdevice.which);
        break;
    case SDL_JOYDEVICEREMOVED:
        half = joycon_find(pads, event->jdevice.which);
        if (!half)
            break;
        joycon_close(half);
        joycon_clear(&pads->left);
        joycon_clear(&pads->right);
        return 1;
    case SDL_WINDOWEVENT:
        if (event->window.event == SDL_WINDOWEVENT_FOCUS_LOST) {
            joycon_clear(&pads->left);
            joycon_clear(&pads->right);
            return 1;
        }
        break;
    case SDL_JOYBUTTONDOWN:
    case SDL_JOYBUTTONUP: {
        half = joycon_find(pads, event->jbutton.which);
        if (!half || !focused || event->jbutton.button >= 16)
            break;
        uint32_t bit = UINT32_C(1) << event->jbutton.button;
        if (event->type == SDL_JOYBUTTONDOWN) {
            half->pressed |= bit & ~half->held;
            half->held |= bit;
        } else {
            half->held &= ~bit;
        }
        break;
    }
    case SDL_JOYHATMOTION: {
        half = joycon_find(pads, event->jhat.which);
        if (!half || !focused || event->jhat.hat != 0)
            break;
        Uint8 hat = event->jhat.value;
        int x = !!(hat & SDL_HAT_RIGHT) - !!(hat & SDL_HAT_LEFT);
        int y = !!(hat & SDL_HAT_DOWN) - !!(hat & SDL_HAT_UP);
        half->x = half == &pads->left ? -y : y;
        half->y = half == &pads->left ? x : -x;
        break;
    }
    }
    return 0;
}

#endif
