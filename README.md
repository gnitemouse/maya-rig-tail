# Rig Tail

Rig Tail is a set of Maya tools that build a tail rig from a joint chain. It
is for riggers who need stretchy tails, tentacles or similar chains with
IK/FK switching, and for the animators who pose them.

| Tool | What it's for |
|---|---|
| [Joint Chain Builder](#joint-chain-builder) | Create a joint chain, or change its joint count. Optional |
| [Tail Setup](#tail-setup) | Orient and mirror the joints. Optional |
| [Tail Builder](#tail-builder) | Build the rig |
| [Tail Picker](#tail-picker) | Animate the built rig |
| [Tail Reload](#tail-reload) | Load the tools again after a change to the code |

## Requirements

- Maya 2024 to 2027. No plugins are needed.
- A joint chain for each tail, named like `BN_tail_00_jnt`, `BN_tail_01_jnt` and
  so on. Joint Chain Builder can make one, and the naming can be changed.

## Install

**Drag and drop.** Drag `install.py` from a file browser into the Maya viewport.
Choose where to install and which shelf buttons to add. The buttons appear on
the active shelf and work at once. Keep `install.py` next to the `rigTail`
folder when you drag it.

| Choice | Result |
|---|---|
| **Default (maya/modules)** | Copies the tools to `~/Documents/maya/modules/`. You can then move or delete the download |
| **Current (this folder)** | Runs the tools from where they are, so a `git pull` updates them |
| **Other...** | Copies the tools to a folder you choose, such as a shared network folder |

**Update.** Install again over the old version, then click **TailReload** or
restart Maya.

**By hand.** Copy `rigTail/` and `rigTail.mod` into
`~/Documents/maya/modules/` and restart Maya. This adds no shelf buttons.

**Uninstall.** Drag `uninstall.py` into the viewport. It removes the shelf
buttons and the installed files. A folder that you installed with **Current** is
kept.

## Quick start

1. Name the joints of your tail as described under
   [Requirements](#requirements). To have a mesh bound to them, name it after the
   tail, such as `tail_geo`.
2. Click **TailBuild** on the shelf, then **Edit Rig Parts**.
3. Select the joints in the scene, click **Get from Selected Joints**, then
   **OK**.
4. Set **Root Name**, the name for the rig's top group, and click **Build Rig**.
5. Click **TailPicker** to select, pose and key the controls.

To do the same from the Script Editor:

```python
import rig_tail as rt
import rig_tail_constants as rt_constants

rt_constants.RIGPARTS = ['tail']                      # the names of the tails
rt.rig_tail_multiple(root='creature', fk=True, ik=True)
```

## Joint Chain Builder

Joint Chain Builder (Chain) creates BN joint chains between two objects and
re-spaces existing chains, at the same or a new joint count. Use it before
Setup, when a chain doesn't exist yet, has the wrong joint count, or needs a
taper.

Launch it from the **ChainBuild** shelf button or with
`rig_tail_chain_build_ui.show_ui()`. Select a joint of each chain and click
**Select**, set **Joint Count** and **Spacing**, then click **Build Joints**.
For a new chain, select the two objects that mark its ends instead.

- Spacing can keep a chain's current pattern, make the segments even, or taper
  them from one end to the other.
- Existing joints are reused where the count allows, so they keep their custom
  attributes.
- Chains that are skinned or already rigged are skipped.
- Chain only positions joints. Run Tail Setup to orient them, or tick **Orient
  joints**.

For the spacing profiles and how repeat builds work, see
[Joint Chain Builder](rig_tail_documentation.md#joint-chain-builder) in the
documentation.

## Tail Setup

Tail Setup (Setup) orients and mirrors the joints before a build. Use it when a
chain twists along its length, when a left and right pair doesn't bend
symmetrically, or to make one side from the other.

Launch it from the **TailSetup** shelf button or with `rig_tail.main_setup()`.
Tick the steps you need, then click **Run Setup**.

- **Orient Joints** takes out the twist and keeps the joints in place.
- **Mirror Orient** makes a pair face as mirror images. **Mirror Joints** mirrors
  positions, and builds the other side if it doesn't exist.
- **Dry Run** lists the changes in the Script Editor and changes nothing.
- **Roll Chain** turns a single tail that faces the wrong way.

For the mirror options and the limits, see
[Tail Setup](rig_tail_documentation.md#tail-setup) in the documentation.

## Tail Builder

Tail Builder (Build) creates the controls and everything that moves the joints.
Run it again whenever the joints, the model or a setting changes.

Launch it from the **TailBuild** shelf button or with `rig_tail.main()`. List
your tails in **Edit Rig Parts**, choose the options, then click **Build Rig**.

- A tail can have spline controls, IK controls, FK controls that slide along it,
  or all of them, with a switch for each tail.
- Stretch, twist, curl, wave and noise are attributes in the channel box. One
  set on the cog can drive every tail.
- A rebuild keeps painted weights, keys, constraints and control shapes, so you
  can rebuild an animated rig. Each has a **Keep** option that you can turn off.
- A tail that you untick in **Edit Rig Parts** is left alone.

For every option, see [Tail Builder](rig_tail_documentation.md#tail-builder) in
the documentation, and for what a rebuild keeps, see
[Rebuilding a rig](rig_tail_documentation.md#rebuilding-a-rig).

## Tail Picker

Tail Picker (Picker) is the window for animating built tails. It also works on a
referenced rig.

Launch it from the **TailPicker** shelf button or with
`rig_tail_picker.show_ui()`. Pick the tails in the list, then use the buttons.

- Select controls, and mirror, flip, reset or key their pose.
- Copy a pose or keys, and paste them on another tail or at another frame. Offset
  the keys so that the motion follows on from base to tip.
- Change between modes. With **Match pose when switching** ticked, the tail keeps
  its pose.
- Choose what a control follows, for example to leave the tip in place while the
  body moves.
- Every action is one undo step.

For each panel, see [Tail Picker](rig_tail_documentation.md#tail-picker) in the
documentation.

## Tail Reload

Tail Reload (Reload) loads the tools again. Use it after you install an update
or edit `rig_tail_constants.py` while Maya is open.

Click the **TailReload** shelf button. The Rig Tail windows that are open close
and open again with the new code. The settings go back to the default
config file, so load another config again if you were using one. After an edit
to any other file, opening a tool from the shelf is enough.

## Configuration

Settings are changed in the Tail Builder and Tail Setup windows, or in
`rig_tail_constants.py`. **Save Config** writes them to a file, and **Load
Config** reads them in another scene or on another computer. For the list, see
[Settings](rig_tail_documentation.md#settings) in the documentation.

## Documentation

[rig_tail_documentation.md](rig_tail_documentation.md) is the reference: what
each feature does, where to find it, its options and its functions. Start with
[Find a feature](rig_tail_documentation.md#find-a-feature).

## Credits

Variable FK follows the elephant-trunk rig Jeff Brodsky presented for
*Tembo* ([vimeo.com/72424469](https://vimeo.com/72424469)). Serguei
Kalentchouk's [Variable FK Revisited](https://medium.com/@k_serguei/variable-fk-revisited-9e8435c0c337)
covers the same method built as a compiled C++ node.

Shelf icon: [Octopus](https://icons8.com/icons/set/octopus) icon by
[Icons8](https://icons8.com). Free use requires this link, so keep it if you
ship the icon, or replace `icons/octopus*.png` with your own art.

## License

[MIT License](LICENSE)

© 2026 Daisy Jane (@gnitemouse)
