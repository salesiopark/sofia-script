"""A tiny fake game host for host examples (예제2-14, 언어명세 10장).

It registers what the example uses — `Circle`, `Group`, `Text`, `Timer`, `COLORS`, `screen` —
and then plays a few frames: every frame it calls `update(e)` on live display objects
(removing those that return true), advances timers, and sends one tap to objects with `onTap`.
At the end it writes a short log so the run can be checked.
"""

import math

from sofia.values import SObj, SDict, Closure, BoundMethod, truthy, to_str

FRAME_MS = 1000 / 60


class FakeHost:
    def __init__(self, frames=60, tap_at=10):
        self.frames = frames
        self.tap_at = tap_at
        self.objects = []          # live display objects, in creation order
        self.timers = []
        self.log = []

    # ---------------------------------------------------------- registration
    def setup(self, interp):
        host = self

        def display_init(interp, args, info):
            o = args[0]
            o.native.update(x=0.0, y=0.0, children=[], text=None)
            host.objects.append(o)
            return []

        def set_xy(interp, args, info):
            o = args[0]
            o.native['x'], o.native['y'] = args[1], args[2]
            return [o]

        def get_x(interp, args, info):
            return [args[0].native['x']]

        def get_y(interp, args, info):
            return [args[0].native['y']]

        def set_y(interp, args, info):
            args[0].native['y'] = args[1]
            return [args[0]]

        def add_to(interp, args, info):
            child, group = args[0], args[1]
            group.native['children'].append(child)
            return [child]

        def circle_init(interp, args, info):
            display_init(interp, args, info)
            args[0].native['radius'] = args[1] if len(args) > 1 else 10.0
            return []

        def text_init(interp, args, info):
            display_init(interp, args, info)
            args[0].native['text'] = args[1] if len(args) > 1 else ''
            return []

        def set_string(interp, args, info):
            args[0].native['text'] = args[1]
            return [args[0]]

        common = {'setXY': set_xy, 'getX': get_x, 'getY': get_y, 'setY': set_y, 'addTo': add_to}
        interp.register_class('Group', dict(common, init=display_init))
        interp.register_class('Circle', dict(common, init=circle_init))
        interp.register_class('Text', dict(common, init=text_init, setString=set_string))

        def timer_init(interp, args, info):
            t = args[0]
            t.native.update(ms=args[1], fn=args[2], count=args[3] if len(args) > 3 else 1.0, left=args[1])
            host.timers.append(t)
            return []

        def timer_cancel(interp, args, info):
            args[0].native['count'] = 0.0
            return []

        interp.register_class('Timer', {'init': timer_init, 'cancel': timer_cancel})
        interp.register_table('COLORS', {'yellow': '#ffff00', 'skyBlue': '#87ceeb', 'red': '#ff0000'})
        interp.register_table('screen', {'centerX': 540.0, 'centerY': 960.0, 'endX': 1080.0, 'endY': 1920.0})

    # ---------------------------------------------------------- game loop
    def run(self, interp):
        for frame in range(self.frames):
            event = SDict({'dt': FRAME_MS / 1000})
            for o in list(self.objects):
                m = o.cls.methods.get('update')
                if isinstance(m, Closure):
                    r = interp.through_c(interp.call_closure, m, [event], o)    # (C: sf_pcallmethod)
                    if r and truthy(r[0]):
                        self.objects.remove(o)
            if frame == self.tap_at:
                for o in list(self.objects):
                    m = o.cls.methods.get('onTap')
                    if isinstance(m, Closure):
                        interp.through_c(interp.call_closure, m, [SDict({'x': 0.0, 'y': 0.0})], o)
            for t in list(self.timers):
                n = t.native
                if n['count'] <= 0:
                    continue
                n['left'] -= FRAME_MS
                if n['left'] <= 0:
                    n['left'] += n['ms']
                    if n['count'] != math.inf:
                        n['count'] -= 1
                    interp.call_value(n['fn'], [])
        for o in self.objects:
            if o.native.get('text') is not None:
                self.log.append(f"text: {o.native['text']}")
        self.log.append(f'objects: {len(self.objects)}')
