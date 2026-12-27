# Accessibility

## Keyboard

Use Command on macOS and Ctrl on Windows and Linux. Click the widget first if it
does not have the keyboard.

| Key | Action |
| --- | --- |
| Command/Ctrl + R, or F5 | Refresh |
| Command/Ctrl + , | Open Settings |
| Command/Ctrl + D | Switch between detailed and compact view |
| Command/Ctrl + arrow keys | Move the widget |
| Command/Ctrl + Q or W | Quit |
| Tab, Shift + Tab | Move between buttons |
| Enter or Space | Press the focused button |
| Escape | Close Settings without saving |

The focused control has a white outline. In detailed view, the footer names the
icon button that has focus or is under the pointer, with its shortcut. A refresh
does not move the focus.

## Text

Text is at least 9 points and has a contrast of at least 4.5:1 against its
background. Status is always written out, not only shown by color. Settings
scrolls when the screen is too short for it.

## Known limits

- **Screen readers cannot read the widget.** The buttons are drawn on canvases,
  and Tk has no screen-reader support before
  [version 9.1](https://www.tcl-lang.org/man/tcl9.1/TkCmd/accessible.html).
  Use the [collector CLI](collector-cli.md) for text output.
- The app does not follow the system's high-contrast or text-size settings.
- With many providers on a narrow screen, compact view can cut off names.
