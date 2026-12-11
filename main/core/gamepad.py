"""XInput recording and optional virtual Xbox controller playback."""
import ctypes
import time

BUTTONS = {'UP': 0x0001, 'DOWN': 0x0002, 'LEFT': 0x0004, 'RIGHT': 0x0008,
           'START': 0x0010, 'BACK': 0x0020, 'L3': 0x0040, 'R3': 0x0080,
           'L1': 0x0100, 'R1': 0x0200, 'A': 0x1000, 'B': 0x2000,
           'X': 0x4000, 'Y': 0x8000}
TRIGGERS = {'L2': 'bLeftTrigger', 'R2': 'bRightTrigger'}
STICKS = {'LS': ('sThumbLX', 'sThumbLY'), 'RS': ('sThumbRX', 'sThumbRY')}


class XInputGamepad(ctypes.Structure):
    _fields_ = [('wButtons', ctypes.c_ushort), ('bLeftTrigger', ctypes.c_ubyte),
                ('bRightTrigger', ctypes.c_ubyte), ('sThumbLX', ctypes.c_short),
                ('sThumbLY', ctypes.c_short), ('sThumbRX', ctypes.c_short),
                ('sThumbRY', ctypes.c_short)]


class XInputState(ctypes.Structure):
    _fields_ = [('packet', ctypes.c_uint32), ('gamepad', XInputGamepad)]


def read_states():
    """Return connected XInput controllers, indexed by Windows controller number."""
    try:
        dll = ctypes.windll.xinput1_4
    except (AttributeError, OSError):
        try:
            dll = ctypes.windll.xinput9_1_0
        except (AttributeError, OSError):
            return {}
    states = {}
    for index in range(4):
        state = XInputState()
        if dll.XInputGetState(index, ctypes.byref(state)) == 0:
            g = state.gamepad
            states[index] = {**{name: bool(g.wButtons & mask) for name, mask in BUTTONS.items()},
                             **{name: getattr(g, attr) for name, attr in TRIGGERS.items()},
                             **{name: (getattr(g, attrs[0]), getattr(g, attrs[1])) for name, attrs in STICKS.items()}}
    return states


def record_changes(previous, current, timestamp=None):
    """Convert button/trigger state changes into timestamped events."""
    timestamp = time.time() if timestamp is None else timestamp
    events = []
    for index in sorted(set(previous) | set(current)):
        old, new = previous.get(index, {}), current.get(index, {})
        for name in (*BUTTONS, *TRIGGERS):
            before, after = old.get(name, 0), new.get(name, 0)
            if name in TRIGGERS:
                before, after = int(before), int(after)
            else:
                before, after = int(bool(before)) * 255, int(bool(after)) * 255
            if before != after:
                events.append({'type': 'gamepad', 'name': name, 'value': after,
                               'controller': index, 'time': timestamp})
        for name in STICKS:
            before, after = old.get(name, (0, 0)), new.get(name, (0, 0))
            if before != after:
                events.append({'type': 'gamepad', 'name': name, 'x': after[0], 'y': after[1],
                               'controller': index, 'time': timestamp})
    return events


class VirtualGamepad:
    def __init__(self):
        import vgamepad as vg
        self.vg = vg
        self.pad = vg.VX360Gamepad()

    def apply(self, event):
        name = event['name'].upper()
        if name in STICKS:
            method = self.pad.left_joystick if name == 'LS' else self.pad.right_joystick
            method(x_value=int(event['x']), y_value=int(event['y']))
            self.pad.update()
            return
        value = max(0, min(255, int(event.get('value', 0))))
        if name in TRIGGERS:
            getattr(self.pad, 'left_trigger' if name == 'L2' else 'right_trigger')(value=value)
        else:
            names = {'UP': 'DPAD_UP', 'DOWN': 'DPAD_DOWN', 'LEFT': 'DPAD_LEFT',
                     'RIGHT': 'DPAD_RIGHT', 'L1': 'LEFT_SHOULDER', 'R1': 'RIGHT_SHOULDER',
                     'L3': 'LEFT_THUMB', 'R3': 'RIGHT_THUMB'}
            button = getattr(self.vg.XUSB_BUTTON, 'XUSB_GAMEPAD_' + names.get(name, name))
            (self.pad.press_button if value else self.pad.release_button)(button=button)
        self.pad.update()

    def reset(self):
        self.pad.reset()
        self.pad.update()
