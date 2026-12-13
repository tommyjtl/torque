"""Finite textured 3D scene with local camera controls; no MCU access."""
import math
from screen_common import Metrics, controls, input_context, options, raylib_window


def main():
    args = options('3d')
    if args is None:
        return
    import pyray as r
    r.set_trace_log_level(3)
    raylib_window(r, args, 'Torque 3D: 4/6 orbit, 8/2 zoom, 5 pause, 0 exit')
    model = texture = None
    try:
        if not r.is_window_ready():
            raise RuntimeError('Raylib could not create a desktop window')
        r.set_target_fps(60)
        image = r.gen_image_checked(128, 128, 16, 16, r.Color(35,45,65,255), r.Color(75,95,115,255))
        try:
            texture = r.load_texture_from_image(image)
        finally:
            r.unload_image(image)
        model = r.load_model_from_mesh(r.gen_mesh_plane(20, 20, 1, 1))
        model.materials[0].maps[r.MATERIAL_MAP_ALBEDO].texture = texture
        camera = r.Camera3D(r.Vector3(10,10,12), r.Vector3(0,0,0), r.Vector3(0,1,0), 50, r.CAMERA_PERSPECTIVE)
        side = math.ceil(math.sqrt(args.objects))
        spacing = min(2., 16/max(side,1))
        boxes = [(r.Vector3((i % side-(side-1)/2)*spacing, .65,
                            (i // side-(side-1)/2)*spacing),
                  r.Color(70+i*29%170, 80+i*41%150, 100+i*17%150,255))
                 for i in range(args.objects)]
        angle, distance, paused = .7, 16., False
        metrics = Metrics(args, 'raylib-3d')
        with input_context(args) as keypad:
            while not r.window_should_close():
                dt, running = metrics.tick()
                if not running:
                    break
                horizontal, vertical, pause, exit_requested = controls(keypad)
                if exit_requested or r.is_key_pressed(r.KEY_ZERO) or r.is_key_pressed(r.KEY_KP_0):
                    break
                paused ^= pause
                metrics.actions['horizontal_frames'] += int(bool(horizontal))
                metrics.actions['vertical_frames'] += int(bool(vertical))
                metrics.actions['pause'] += int(pause)
                if not paused:
                    angle += (horizontal if keypad else .25)*dt
                    distance = max(5, min(25, distance-vertical*5*dt))
                camera.position = r.Vector3(math.sin(angle)*distance, distance*.6, math.cos(angle)*distance)
                r.begin_drawing()
                r.clear_background(r.Color(16,22,36,255))
                r.begin_mode_3d(camera)
                r.draw_model(model, r.Vector3(0,0,0), 1., r.WHITE)
                for pos, color in boxes:
                    r.draw_cube(pos, spacing*.65, 1.3, spacing*.65, color)
                r.end_mode_3d()
                label = '4/6 orbit 8/2 zoom 5 pause | 0 exit' if keypad else 'AUTOPLAY: textured 3D scene | 0 exit'
                r.draw_text(label, 10, 10, 16, r.RAYWHITE)
                r.draw_text(f'{args.objects} cubes | {r.get_fps()} FPS',10,32,16,r.RAYWHITE)
                r.end_drawing()
            r.take_screenshot(str(args.output.with_suffix('.png')))
        metrics.save()
    finally:
        if model is not None:
            r.unload_model(model)
        if texture is not None:
            r.unload_texture(texture)
        r.close_window()


if __name__ == '__main__':
    main()
