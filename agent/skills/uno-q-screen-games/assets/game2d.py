"""Finite paddle starter. Preview is dependency-free; --play opens a window."""
from screen_common import Metrics, controls, input_context, options


def main():
    args = options('2d')
    if args is None:
        return
    import pygame
    pygame.display.init()
    pygame.font.init()
    try:
        screen = pygame.display.set_mode((args.width, args.height)) if args.windowed else \
            pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        args.width, args.height = screen.get_size()
        pygame.display.set_caption('Torque 2D: 4/6 move, 5 pause, 0 exit')
        font = pygame.font.Font(None, 22)
        clock = pygame.time.Clock()
        x, ball_x, ball_y, vx, vy = args.width/2, args.width/2, 60., 100., 100.
        paused, score = False, 0
        metrics = Metrics(args, 'pygame-ce')
        with input_context(args) as keypad:
            while True:
                dt, running = metrics.tick()
                if not running or any(e.type == pygame.QUIT or
                        (e.type == pygame.KEYDOWN and e.key in
                         (pygame.K_0, pygame.K_KP0, pygame.K_ESCAPE))
                        for e in pygame.event.get()):
                    break
                horizontal, _, pause, exit_requested = controls(keypad)
                if exit_requested:
                    break
                paused ^= pause
                metrics.actions['pause'] += int(pause)
                metrics.actions['horizontal_frames'] += int(bool(horizontal))
                if not paused:
                    x = ball_x if keypad is None else x + horizontal*220*dt
                    x = max(35, min(args.width-35, x))
                    ball_x += vx*dt
                    ball_y += vy*dt
                    if ball_x < 7 or ball_x > args.width-7:
                        vx = -vx
                        ball_x = max(7, min(args.width-7, ball_x))
                    if ball_y < 7:
                        vy = abs(vy)
                    if vy > 0 and args.height-40 <= ball_y <= args.height-25 and abs(ball_x-x) <= 40:
                        vy = -abs(vy)
                        score += 1
                    elif ball_y > args.height:
                        ball_x, ball_y, vy = args.width/2, 60., abs(vy)
                screen.fill((15, 20, 35))
                pygame.draw.rect(screen, (60, 220, 160), (int(x)-35, args.height-30, 70, 12))
                pygame.draw.circle(screen, (240, 180, 80), (int(ball_x), int(ball_y)), 7)
                label = f'4/6 move | 5 pause | 0 exit | score {score}' if keypad else f'Autoplay | 0 exit | score {score}'
                screen.blit(font.render(label, True, (235,235,245)), (10,10))
                pygame.display.flip()
                clock.tick(60)
            pygame.image.save(screen, str(args.output.with_suffix('.png')))
        metrics.save()
    finally:
        pygame.quit()


if __name__ == '__main__':
    main()
