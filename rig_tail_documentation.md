# Rig Tail Documentation

Author: Daisy Jane @gnitemouse

A reference to what each Rig Tail feature does, where to find it and how to
use it. The [README](README.md) covers installing and a first build. To change
the code, start with the guide at the top of each module.

## Find a feature

| To | Use | Where to find it |
|---|---|---|
| **Prepare the skeleton** | | |
| Create a joint chain, or change its joint count | [Joint Chain Builder](#joint-chain-builder) | **ChainBuild** shelf button |
| Fix joint orientation, or mirror one side to the other | [Tail Setup](#tail-setup) | **TailSetup** shelf button |
| **Build the rig** | | |
| Build or rebuild the controls | [Tail Builder](#tail-builder) | **TailBuild** shelf button |
| Rebuild an animated rig and keep its keys, constraints and shapes | [Rebuilding a rig](#rebuilding-a-rig) | **Build Rig**, and the **Keep** options in Tail Builder |
| Choose which tails to build, and their order | [Rig parts](#rig-parts) | **Edit Rig Parts**, in Tail Setup or Tail Builder |
| Remove a rig | [Removing a rig](#removing-a-rig) | **Remove Rig**, in Tail Builder |
| **Animate** | | |
| Select a tail's controls | [Tail Picker](#tail-picker) | **TailPicker** shelf button |
| Change between SplineIK, IK, Float and FK | [Modes](#modes) | **Modes** in Tail Picker, or the IKFK Switch attribute |
| Change mode and hold the pose | [Matching a pose](#matching-a-pose) | **Match pose when switching** in Tail Picker |
| Leave a tip in place while the body moves | [Space switching](#space-switching) | **Spaces** in Tail Picker |
| Reset, mirror, flip or key a pose | [Posing](#posing) | **Pose and Key** in Tail Picker |
| Copy a pose or keys to another tail or frame | [Posing](#posing) | **Copy** and **Paste** in Tail Picker |
| Make the keys follow on from base to tip | [Posing](#posing) | **Offset** in Tail Picker |
| Make a tail longer, shorter or thicker | [Stretch and squash](#stretch-and-squash) | Channel box of the tail's base control |
| Add curl, wave or noise | [Animation effects](#animation-effects) | Channel box of the tail's base control |
| Pose several tails at once | [Main Controller](#main-controller) | Channel box of the cog, and **Inherit** in Tail Picker |
| **Adjust the setup** | | |
| Turn one tail to face the right way | [Roll Chain](#roll-chain) | **Roll Chain** in Tail Setup |
| Bend a tail with a few sliding controls | [Variable FK](#variable-fk) | **FK** in Tail Builder |
| Keep painted weights through a rebuild | [Geometry binding](#geometry-binding) | **Weights** in the **Keep** row of Tail Builder |
| Change a name, a default or a control size | [Settings](#settings) | **Configuration Editor** in Tail Builder |

## Terms

| Term | Meaning |
|---|---|
| Rig part | One tail, and everything built for it. Its name is part of the name of every node it owns, such as `L_tail` |
| BN chain | The joints you supply, which the geometry is bound to. Names follow a template, such as `BN_L_tail_00_jnt` |
| End joint | An optional last joint named with `ee`, such as `BN_L_tail_ee_jnt`. It marks the end of the chain and isn't rigged |
| FK chain, IK chain | Copies of the BN chain that the build makes. The controls move these, and the BN chain follows whichever the current mode uses |
| Root, cog, base control | The control hierarchy. The root and the cog are shared by all tails, and each tail has its own base control |
| Light rebuild | A build that keeps the tail's nodes and connects them again. See [Rebuilding a rig](#rebuilding-a-rig) for when it happens |
| Full teardown | A build that deletes the tail's curves and node networks and makes new ones. It keeps the controls that the new settings still have |
| Rest pose | The BN chain's pose at the first build, stored on the joints. Later builds and **Remove Rig** put the chain back in it, moved along with the rig if you moved the whole rig |
| Manifest | A node on each built tail that records its controls, joints and modes. Tail Picker and the animation functions use it to find a tail, also in a referenced scene |

## Tools

Use the tools in this order: Joint Chain Builder, Tail Setup, Tail Builder, Tail
Picker. Only Tail Builder is required.

### Joint Chain Builder

Creates BN joint chains and changes the joint count and spacing of existing
ones. Use it before Tail Setup.

**Where to find it**

| Place | What to use |
|---|---|
| Shelf | **ChainBuild** |
| Script | `rig_tail_chain_build_ui.show_ui()` |

**What you can do**

| To | Do this |
|---|---|
| Re-space chains | Select a joint of each chain and click **Select**. Set **Joint Count** and **Spacing**, then click **Build Joints** |
| Re-space only the end of a chain | Select the joint to start from and click **Select**. Choose **Build from selected joint**, then click **Build Joints** |
| Create a chain | Select two objects that mark its ends and click **Select**. Set the count and spacing, then click **Build Joints** with both still selected |
| Add an end joint | Tick **Add end joint (_ee_)** before you build. The tail gets one segment longer |
| Make the current shape the starting point for later builds | Select a joint of it, click **Select**, then **Bake Joint Chain** |
| Keep an old chain in the scene while a new one takes its name | Select a joint of the old chain, click **Select**, then **Rename Chain**. Give the old chain a name that isn't in the rig parts list |

One undo reverses a whole **Build Joints** click, however many chains it built.

**Spacing profiles**

| Spacing | Result | Spacing Value |
|---|---|---|
| Keep | The chain's own pattern, at the new count | Not used |
| Uniform | Equal segments | Not used |
| Power | Long segments at the base, short ones at the tip | Above 1. The taper is stronger as it rises. Below 1 the taper runs the other way |
| Ratio | The same direction, with each segment a fixed fraction of the one before | Below 1. The taper is stronger as it drops |

At 1, Power and Ratio both give equal segments. The window shows the allowed
range beside the field.

**Options**

| Option | Effect |
|---|---|
| **Invert spacing** | Swaps the base and tip ends of any profile |
| **Keep exact original positions** | A joint that lands on an original joint takes its exact position |
| **Orient joints** | Aims the joints down the chain, as Tail Setup would. Without it, Chain only positions joints |

**What a rebuild keeps**

- The base joint stays where it is, and so does the end of the chain. The end
  is the `_ee_` joint if there is one, and the last BN joint if not.
- Joints are reused where the count allows, with their custom attributes. They
  are renumbered in order down the chain.
- Repeated builds start from the original shape, so they don't add up small
  errors. Moving a joint by hand makes the new shape the original. So does
  opening any Rig Tail tool from the shelf.

**Limits**

- A chain is skipped, with a warning, if any joint to be re-spaced is skinned,
  driven, locked or branching. The other listed chains are still built. A locked
  or driven rotate or jointOrient, keys included, counts only with **Orient
  joints** ticked.
- A lower joint count loses the bends between the joints that remain.
- Keep isn't available for a new chain, which has no pattern to keep.
- **Rename Chain** on a chain whose joints have names of their own, outside the
  naming template, asks first. **Rename** gives every joint a template name,
  such as `BN_tentacleOld_00_jnt`, and keeps the skin on the joints.
  **Cancel** changes nothing.

**Settings**

None are saved. The window opens with its default options each time.

**Functions** (`rig_tail_chain_build`)

| Function | What it does |
|---|---|
| `rebuild(root_joint, n, mode='power', param=None, invert=False, snap=True, orient=False, start_joint=None, add_ee=False)` | Re-spaces one chain to `n` joints |
| `rebuild_selected(n, mode='power', param=None, invert=False, snap=True, orient=False, from_selected=False, add_ee=False)` | Does the same for every selected chain |
| `build_new(start, end, n, rigname=None, mode='uniform', param=None, invert=False, orient=False, add_ee=False)` | Creates a chain between two objects |
| `rename_chain(root_joint, rigname, to_template=False)` | Renames one chain and renumbers it from 00. A chain with names of its own is refused unless `to_template` is True, which gives its joints template names |
| `follows_template(root_joint)` | Returns whether a chain's joint names follow the naming template |
| `clear_cache(root=None)` | Does what **Bake Joint Chain** does, for one chain or for all |

`mode` is the spacing profile in lower case, `param` is the Spacing Value, and
`snap` is **Keep exact original positions**.

To learn how a rebuild works or to change it, read the guide at the top of
[`rig_tail_chain_build.py`](rigTail/scripts/rig_tail_chain_build.py).

### Tail Setup

Orients, mirrors and rolls the BN chains before a build. Use it when a chain
twists along its length, when a left and right pair doesn't bend
symmetrically, or to make one side from the other.

**Where to find it**

| Place | What to use |
|---|---|
| Shelf | **TailSetup** |
| Script | `rig_tail.main_setup()` opens the window. `rig_tail_setup.setup_tails()` runs Setup with the current settings |

**What you can do**

| To | Do this |
|---|---|
| Choose which tails to set up | Click **Edit Rig Parts**. See [Rig parts](#rig-parts) |
| Take the twist out of each chain | Tick **Orient Joints (fix twist)**. See [Orienting](#orienting) |
| Make a pair bend symmetrically | Tick **Mirror Orient (L/R orientation)**. See [Mirroring](#mirroring) |
| Build one side from the other, or correct its shape | Tick **Mirror Joints (L/R positions)**. See [Mirroring](#mirroring) |
| Preview the changes | Tick **Dry Run (preview only)** and run. The Script Editor lists what would change |
| See the result on the joints | Tick **Show Joint Local Axes** |
| Turn one chain to face the right way | Use **Roll Chain (per-tail fix-up)**. See [Roll Chain](#roll-chain) |

Set the options, then click **Run Setup**. The steps always run in the same
order: orient, then mirror. One run with several boxes ticked is enough. One
undo reverses the whole run.

Setup is optional and never runs during a build.

**Limits**

- **Orient Joints** and **Mirror Orient** need a chain to work on. A rig part
  without one is reported and skipped.
- Two chains with the same rig part name are left alone, and the window reports
  the run as incomplete. See [Stray joints](#stray-joints).
- A chain with a locked rotate or jointOrient on any joint isn't oriented,
  mirrored onto or rolled. The warning says which joint. The other chains are
  still done.
- Dry Run doesn't apply to Roll Chain or Show Joint Local Axes, which act at
  once.

**Settings**

| Setting | Where | Effect |
|---|---|---|
| `ORIENT_JOINTS` | **Orient Joints (fix twist)** | Runs the orient step |
| `MIRROR_ORIENT` | **Mirror Orient (L/R orientation)** | Mirrors orientations |
| `MIRROR_JOINTS` | **Mirror Joints (L/R positions)** | Mirrors positions, and builds missing chains |
| `MIRROR_DRYRUN` | **Dry Run (preview only)** | Changes nothing, and logs what would change |

The settings for each step are in its own entry.

**Functions** (`rig_tail_setup`)

| Function | What it does |
|---|---|
| `setup_tails(root=None, dry_run=None)` | Detects the chains and runs the steps that are switched on. `dry_run` overrides `MIRROR_DRYRUN`. Returns a summary of what changed |
| `show_joint_orients(show=True)` | Does what **Show Joint Local Axes** does |

To learn how Setup works or to change it, read the guide at the top of
[`rig_tail_setup.py`](rigTail/scripts/rig_tail_setup.py).

### Tail Builder

Builds the rig: the controls, curves and node networks that move the BN
chains. Run it again whenever the skeleton, the model or a setting changes.

**Where to find it**

| Place | What to use |
|---|---|
| Shelf | **TailBuild** |
| Script | `rig_tail.main()` opens the window. `rig_tail.rig_tail_multiple()` builds with the current settings |

**What you can do**

| To | Do this |
|---|---|
| Choose which tails to build | Click **Edit Rig Parts**. See [Rig parts](#rig-parts) |
| Build, or update a rig | Set the options and click **Build Rig**. See [Rebuilding a rig](#rebuilding-a-rig) |
| Make a full teardown of every included tail | Click **Force Rebuild** |
| Choose what a rebuild keeps on the controls | Tick the **Keep** options. See [Rebuilding a rig](#rebuilding-a-rig) |
| Delete the rig and keep the skeleton | Click **Remove Rig**. See [Removing a rig](#removing-a-rig) |
| Keep a setup for another scene | Click **Save Config**, and **Load Config** in the other scene |
| Change names, control counts or sizes | Use the buttons under **Configuration Editor**. See [Settings](#settings) |

Before a build, the window asks if the build would delete work on the
controls, or add joints without weights to a painted mesh. **Cancel** changes
nothing.

One undo reverses a whole **Build Rig** or **Force Rebuild** click. On a large
rig the undo can take a while.

**Build options**

| Row | Option | What it builds |
|---|---|---|
| **Build** | **FK** | The FK mode. See [Variable FK](#variable-fk) |
| **Build** | **Indiv FK** | An extra FK control on every joint. See [Indiv FK](#indiv-fk) |
| **Build** | **IK** | The SplineIK, IK and Float modes. See [Modes](#modes) |
| **Build** | **Stretchy** | The stretch, squash and thickness attributes. See [Stretch and squash](#stretch-and-squash) |
| **Rig** | **Bind Geometry** | The skinCluster on each tail's mesh. See [Geometry binding](#geometry-binding) |
| **Rig** | **Inherit (Attrs from)** | One set of attributes on the cog for all tails. See [Main Controller](#main-controller) |
| **Features** | **Wave**, **Curl**, **Noise**, **Loop** | The attributes of that effect. See [Animation effects](#animation-effects) |

FK or IK has to stay ticked.

The boxes in the **Keep** row don't build anything. They choose what a rebuild
keeps: **Weights**, **Constraints**, **Keys** and **Shapes**. This document
calls them by the row and the box, such as **Keep Weights**. **Weights** is
gray while **Bind Geometry** is off, because the build then leaves the mesh
alone. The others don't depend on another option. See
[Rebuilding a rig](#rebuilding-a-rig).

**Limits**

- The build stops if two BN chains have the same rig part name, or if an
  included rig part has no joints.
- Constraints on the BN joints are deleted. The rig drives those joints.
- Undo doesn't bring back the old default of an attribute if the build changed
  it. The attribute's value does come back. [Posing](#posing)'s **Reset** then uses the new
  default.

**Settings**

The build options, `RIGPARTS` and `ROOT` (**Root Name**) are described under
[Settings](#settings).

**Functions** (`rig_tail`)

| Function | What it does |
|---|---|
| `rig_tail_multiple(root=None, fk=True, ik=True)` | Builds every included rig part. `root` is the name of the rig's top group |
| `rig_tail_single(root=None, fk=True, ik=True, start_jnt=None, end_jnt=None)` | Builds one tail and leaves the others alone. `root` is its rig part name. On a rig without other tails, the rig takes that name too |
| `rig_tail_selected(root=None, fk=True, ik=True)` | Builds the tails whose first joints are selected, and every other included tail |
| `main()` | Opens the window |
| `reopen_windows()` | Closes the open Rig Tail windows and opens them again. **TailReload** calls it |

`rig_tail_single` and `rig_tail_selected` also build a tail that is excluded.
They include it again.

To see the order of a build, read [Build order](#build-order). To change the
build, read the guide at the top of
[`rig_tail.py`](rigTail/scripts/rig_tail.py).

### Tail Picker

Selects, poses, keys and switches the controls of built tails. Use it to
animate. It also works on a referenced rig.

**Where to find it**

| Place | What to use |
|---|---|
| Shelf | **TailPicker** |
| Script | `rig_tail_picker.show_ui()` |

**What you can do**

| Panel | What it does |
|---|---|
| **Tails** | Lists every tail in the scene. Everything in the window acts on the tails you pick here. **Get from Selected** picks the tails of the selected controls |
| **Controls** | Has a button for each control of the first picked tail. Click selects, Shift toggles and Ctrl deselects. Click a row's name to select the row. The **Rig** row has the root and cog |
| **Modes** | Switches the mode, or poses the current mode to match another. **Key Mode** adds the mode switch to the **Key** row. See [Modes](#modes) and [Matching a pose](#matching-a-pose) |
| **Pose and Key** | Copies, pastes, flips, mirrors and resets poses, and copies, pastes, deletes, sets and offsets keys. See [Posing](#posing) |
| **Inherit** | Chooses where the tails' attributes come from. **Key Inherit** adds this choice to the **Key** row. See [Main Controller](#main-controller) |
| **Spaces** | Has a menu for the base control, and for the tip control of the current mode. See [Space switching](#space-switching) |

**All Controls**, **Base Control** and **Active Mode** keep those controls of
every picked tail selected, also when you change the mode or pick other tails.
**Base Control** and **Active Mode** can be on together. Selecting anything else
turns them off.

The Controls, Modes, Pose and Key, and Spaces panels show the first picked tail.
A panel is hidden when that tail has nothing to show in it.

**Root** and **Cog** select the controls that the shown tail's character has for
all its tails. They stay when no tail is picked, and then select those of the
last tail shown. The other buttons in the window leave these two controls alone.

Every action is one undo step. It sets keys only on channels that are already
animated. **Key** keys them all, and so does a match or a space switch on a tail
whose switch has keys. The buttons of the **Key** row change keys only.

**Limits**

- The window acts on picked tails only. A selected control of another tail is
  ignored.
- **Root** or **Cog** is grayed out if the scene doesn't have that control. Its
  tooltip says why. After you put the control back, click **Refresh**.
- If only the root or cog is selected, the Pose and Key buttons act on the whole
  picked tails. Key the root and cog in Maya.
- A copied pose or copied keys are gone when the window closes.
- An action that can't be done shows the reason at the bottom of the window.
- A rig has to be built or rebuilt with a version that writes a manifest before
  the Picker lists it.

To learn how the window works or to change it, read the guide at the top of
[`rig_tail_picker.py`](rigTail/scripts/rig_tail_picker.py).

### Tail Reload

Loads the Rig Tail modules again. Use it after you edit
`rig_tail_constants.py`, or after you install an update in an open Maya
session.

**Where to find it**

| Place | What to use |
|---|---|
| Shelf | **TailReload** |

The Rig Tail windows that are open close, and open again in the same place with
the new code. If none is open, no window opens. The shelf command also has
commented examples of the chain, setup, build and test calls, to copy into the
Script Editor.

**Limits**

- The settings go back to the default config file, or to the values in
  `rig_tail_constants.py` if there is none. A config that you loaded from
  another file has to be loaded again.
- Changes in an open window that you haven't saved with **Save Config** are
  lost. What you typed or picked in Joint Chain Builder and Tail Picker is
  cleared.

The other shelf buttons load the modules again too, except
`rig_tail_constants`, so your settings stay. See
[Module loading](#module-loading).

## Rig parts

A rig part is one tail. `RIGPARTS` lists the names of the tails to set up and
build, and every tool uses that list.

**Where to find it**

| Place | What to use |
|---|---|
| Tail Setup, Tail Builder | **Edit Rig Parts**. Both windows edit the same list |
| Script | `RIGPARTS` and `RIGPARTS_EXCLUDE` in `rig_tail_constants` |

**What you can do**

| To | Do this |
|---|---|
| Fill the list from the scene | Select joints of each tail and click **Get from Selected Joints**. This replaces the list and includes every tail in it |
| Add a tail | Click **Add** and type its name. You get a warning if the scene has no joints for it |
| Rename a tail | Select it and click **Rename**. Its nodes in the scene are renamed at once |
| Leave a tail alone | Untick it. See [Excluding a tail](#excluding-a-tail) |
| Change the order | Drag it. See [Order](#order) |
| Take a tail off the list | Select it and click **Remove**. If it is built, you are asked first and its rig is deleted. See [Removing a rig](#removing-a-rig) |

**Names**

| Name | What it does |
|---|---|
| Any name | Finds the BN chain whose joints have it in their names. `tail` finds `BN_tail_00_jnt`, and not `BN_L_tail_00_jnt` |
| `L_` and `R_` in front of the same name | Makes the two tails a pair, for mirroring in Setup and in posing |

A name can have letters, digits and underscores, and can't start with a digit.

### Excluding a tail

Keeps a tail as it is while you work on the others. Use it to protect a
finished tail.

**What you can do**

| To | Do this |
|---|---|
| Exclude a tail | Untick it in **Edit Rig Parts** |
| Include it again | Tick it |

An excluded tail keeps its place in the list.

**Effect on each tool**

| Tool | An excluded tail |
|---|---|
| Tail Setup | Isn't oriented, mirrored or unbound. If it is half of a pair, the pair isn't mirrored |
| Roll Chain | Can still be rolled |
| Tail Builder | Keeps its rig, its animation and its geometry binding |
| **Remove Rig** | Keeps its rig, and the rig hierarchy stays for it |

A built tail that is no longer on the list is left alone by a build in the same
way. **Remove Rig** does take it.

**Settings**

| Setting | Where | Effect |
|---|---|---|
| `RIGPARTS_EXCLUDE` | The tick boxes in **Edit Rig Parts** | Lists the excluded tails |

### Order

The order of the list is the order in which the cog shows each tail's IKFK
switch and Inherit attribute. Drag a tail to move it. The cog follows at the
next build.

Nothing else moves a tail:

| Action | Where a tail goes |
|---|---|
| Exclude | It stays in its place |
| **Add** | Back to its old place if the cog still has its switch, and otherwise after the selected tail |
| **Get from Selected Joints** | Listed tails keep their order, and new ones are added |
| Mirror Joints adds the other side | After the side it was made from |

If a tail is excluded, the cog keeps its current order until that tail is
included in a build again.

### Rebuilding a rig

Builds a tail again over its old rig, and keeps the work on its controls. Use
it whenever the skeleton, the model or a setting changes, also on a rig that
is already animated.

**Where to find it**

| Place | What to use |
|---|---|
| Tail Builder | **Build Rig** or **Force Rebuild**, with the boxes in the **Keep** row |
| Script | `rig_tail.rig_tail_multiple()` rebuilds with the current settings. `rig_tail_keep.losses()` lists what it would delete |

**Light rebuild or full teardown**

**Build Rig** decides for each tail. It makes a full teardown when any of these
is true, and a light rebuild otherwise:

- The BN chain's joint count or positions changed since the last build.
- `NUM_CTRL_FK`, `NUM_CTRL_IK`, **Indiv FK**, **FK** or **IK** changed since the
  last build.
- The tail wasn't built since Maya started or since you clicked **TailReload**,
  so there is nothing to compare it with.
- You opened another scene, or another version of the same one, since the last
  build.

**Force Rebuild** makes a full teardown of every included tail. Both kinds keep
the same work, and both follow the **Keep** options.

**What a rebuild keeps**

The **Keep** options are all on by default.

| Option | What it keeps | When it is off |
|---|---|---|
| **Keep Weights** | Painted skin weights | See [Geometry binding](#geometry-binding) |
| **Keep Constraints** | The constraints you added to the tail's controls and their groups, with their offsets. Also a target you added to a constraint that the build made on a group, with its offset and weight | They are deleted. The control keeps the pose they gave it if **Keep Keys** is on |
| **Keep Keys** | On the tail's controls: the pose, the values of the build's attributes, the visibility, their keys, driven keys and animation layers, and the space each control is in. The tail's mode, with its keys | The controls are back at rest, with default attribute values, space and mode |
| **Keep Shapes** | The curves and colors of all controls | Every control gets a new shape, except the types with **Preserve** ticked in **Edit Constants: Control Size** |

These are kept with any option:

- The root and cog: pose, keys, the visibility options, the ALL TAILS
  attributes and the keys of each tail's Inherit. A tail on Cog without such
  keys goes to Base. See [Main Controller](#main-controller).
- Where you moved the whole rig: the top group, and the **Offset Parent
  Matrix** of the root and cog. The tails are rebuilt where the rig is now.
- Connections from other nodes into the controls, such as an expression. That
  includes another control that drives one through a node.
- Everything else on a control: attributes you added, objects under it, sets,
  display layers, rotate order, and what is connected or constrained to it.
- Driven keys on other rigging in the scene.

Turning a build option off removes its attributes and their keys at the next
build.
An excluded tail keeps them, because a build doesn't touch it.

Before a build that would delete such work, the window lists it and asks. One
undo brings the work back.

**Limits**

- A control that the new settings don't have is deleted with everything on it,
  and a warning lists it. This happens with a lower `NUM_CTRL_FK` or
  `NUM_CTRL_IK`, a shorter chain, or an option that is off. Objects under the
  control move out and stay in place.
- With other control counts, a control with the same name can be at another
  place on the tail. It keeps its values, and they give another pose. The same
  goes for joints that have moved.
- A link that reads an FK or IK joint breaks at a rebuild. Read the BN joints
  instead.
- If a mode switch or the visibility of a control is locked, or driven by
  anything but ordinary keys, a rebuild leaves it alone, with a warning.
- The question before a build doesn't cover painted weights with **Keep
  Weights** off.

**Settings**

| Setting | Where | Effect |
|---|---|---|
| `KEEP_CONSTRAINTS`, `KEEP_KEYS`, `KEEP_SHAPES` | **Keep Constraints**, **Keep Keys**, **Keep Shapes** in Tail Builder | Decide what a rebuild keeps. A config file without them turns them on |
| `KEEP_WEIGHTS` | **Keep Weights** in Tail Builder | See [Geometry binding](#geometry-binding) |
| `PRESERVE_CTRL` | **Preserve** in **Edit Constants: Control Size** | With **Keep Shapes** off, keeps the shapes of that kind of control |
| `JOINT_POS_TOLERANCE` | The config file, or a script | How far a joint can move and still count as unchanged |
| `FORCE_REBUILD` | **Force Rebuild** turns it on for one build | Makes a full teardown of every included tail. It is never saved in a config |

**Functions** (`rig_tail_keep`)

| Function | What it does |
|---|---|
| `losses(fk, ik, parts=None)` | Returns the work on the controls that a build with the current settings would delete, by reason. Changes nothing |
| `keeps(option)` | Returns whether a Keep option, such as `'KEEP_KEYS'`, is on |
| `keeping()` | The context that a build runs in. Its `set_aside(fk, ik, parts=None)` takes keys and constraints off the controls, and they go back at the end, also after an error |

To learn how a rebuild keeps the work or to change it, read the guide at the
top of [`rig_tail_keep.py`](rigTail/scripts/rig_tail_keep.py).

### Removing a rig

Deletes what the build made and leaves the skeleton and the geometry. Use it to
start over, or to hand the scene on.

**Where to find it**

| Place | What it removes |
|---|---|
| **Remove Rig** in Tail Builder | Every included tail, and built tails that are no longer on the list |
| **Remove** in **Edit Rig Parts** | The selected tails. They also leave the list |
| Script | `rig_tail_cleanup.remove_rig()` |

Both buttons ask first.

**What stays**

- The BN chains, at their rest pose, with the geometry still bound to them.
- The rig hierarchy, if another tail is still built in it.
- The rig hierarchy with its root and cog, if other rigging uses it. That means
  a node Rig Tail didn't make under one of its groups, or a constraint that
  follows the root or cog.

Otherwise the hierarchy is deleted too. Everything in it that Rig Tail didn't
make moves to the top level of the scene first. That includes objects you put
under a control, which stay in place.

**Limits**

- The controls are deleted with their animation. One undo brings the rig back.
- Undo doesn't put a tail's name back in **Edit Rig Parts** if you removed it
  there. Add the name again.
- The tails go back to the rest pose they had in the scene. If the hierarchy
  stays, put the root and cog back to their default pose before you remove a
  rig, or the tails end up offset from the body.

**Functions** (`rig_tail_cleanup`)

| Function | What it does |
|---|---|
| `remove_rig(parts=None)` | Removes the rig parts in `parts` and takes them off the list. Without `parts`, does what **Remove Rig** does |
| `removal_scope(parts=None)` | Returns which parts a removal takes and which it leaves |

To learn how a removal works or to change it, read the guide at the top of
[`rig_tail_cleanup.py`](rigTail/scripts/rig_tail_cleanup.py).

## Skeleton features

These are the steps of [Tail Setup](#tail-setup). They change the BN chains, so
run them before you build.

### Orienting

Aims every joint down its chain with one shared up direction, so the tail bends
in a plane instead of twisting. Joint positions don't change.

**Where to find it**

| Place | What to use |
|---|---|
| Tail Setup | **Orient Joints (fix twist)**, with the up mode beside it, then **Run Setup** |

**Up modes**

The joint positions decide where a joint aims. The up mode decides the roll
around that aim.

| Up mode | Where the roll comes from | Use it |
|---|---|---|
| Cascade | The chain's first joint as it is now | On a skeleton that is already set up. It keeps mirrored orientations and Roll Chain changes |
| Best-fit | The plane the chain bends in | On a raw skeleton, the first time. It overwrites mirrored orientations and Roll Chain changes |

**Limits**

- On a nearly straight chain, Best-fit has no bend to read and uses a world
  axis. A pair can then come out unmirrored.

**Settings**

| Setting | Where | Effect |
|---|---|---|
| `ORIENT_JOINTS` | **Orient Joints (fix twist)** | Runs this step |
| `ORIENT_UP_MODE` | The menu beside it | Cascade or Best-fit |
| `ORIENT_AIM_AXIS` | **Aim Axis (down chain)** | The joint axis that points down the chain |
| `ORIENT_UP_AXIS` | **Up Axis (plane normal)** | The joint axis that points along the up direction |

### Mirroring

Makes one side of a pair the mirror image of the other. **Mirror Orient**
changes how the joints face, and **Mirror Joints** changes where they are.

**Where to find it**

| Place | What to use |
|---|---|
| Tail Setup | **Mirror Orient (L/R orientation)** and **Mirror Joints (L/R positions)**, then **Run Setup** |

**What you can do**

| To | Do this |
|---|---|
| Make a pair bend symmetrically | Tick **Orient Joints** and **Mirror Orient** |
| Correct the shape or position of one side | Tick **Mirror Joints** as well |
| Create the missing side | List the finished side in **Edit Rig Parts**, set it as **Mirror Source Side**, and tick **Mirror Joints**. The other side is built and added to the list |

**What each step changes**

| Step | Orientation | Positions | Hierarchy | Can create a chain |
|---|---|---|---|---|
| **Mirror Orient** | Mirrored | Kept | Kept | No |
| **Mirror Joints** | Kept, unless **Mirror Orient** is ticked | Mirrored | The first joint moves under the mirror of the source's parent | Yes |

**Limits**

- The mirror plane goes through the world origin.
- Mirroring copies the source as it is, with any twist. Tick **Orient Joints**
  to clean it first.
- If the parent a chain should go under can't be found, the chain stays where
  it is and is reported.
- If the two sides don't have the same chains in the same hierarchy,
  **Mirror Joints** renames the target side to `<name>_delN` and builds a new
  one. Skin and constraints stay on the renamed joints. This happens only when
  every chain of the source side is on the list.

**Settings**

| Setting | Where | Effect |
|---|---|---|
| `MIRROR_ORIENT`, `MIRROR_JOINTS` | The two tick boxes | Run the steps |
| `MIRROR_SOURCE_SIDE` | **Mirror Source Side** | The side that is copied. The other side is overwritten |
| `MIRROR_AXIS` | **Mirror Axis (plane normal)** | The direction across the character. With x, left and right are along X |
| `MIRROR_BEHAVIOR` | The menu beside **Mirror Orient** | See [Mirror behavior](#mirror-behavior) |

### Mirror behavior

Decides which movements of a mirrored pair look symmetrical when both sides get
the same values.

**Where to find it**

| Place | What to use |
|---|---|
| Tail Setup | The menu beside **Mirror Orient (L/R orientation)** |

**Behaviors**

The aim axis runs down the chain and the up axis is the one set as **Up Axis**.
Roll is the third axis. A minus means that the axis points the opposite way to
the mirror image of the source's axis.

| Behavior | Axes | Rotations that mirror | Translations that mirror |
|---|---|---|---|
| Mirror | `-aim -roll -up` | All three | None |
| Symmetric | `+aim +roll -up` | Up | Aim, roll |
| Parallel | `+aim -roll +up` | Roll | Aim, up |

Mirror suits a rig that is posed by rotating its controls, and it is what
Maya's own **Mirror Joints** calls Behavior. With it, the aim axis of the
mirrored side points back up the chain.

The build reads the joints and not the setting. It gives the curl, wave, noise,
twist, roll and offset attributes the signs that make the pair follow the behavior
you chose.

**Limits**

- A rig keeps the behavior its skeleton was mirrored with until you run Setup
  again. If the setting and the skeleton disagree, the build logs it.
- [Roll Chain](#roll-chain) at 180 turns Symmetric into Parallel and back on
  one chain. No roll gives Mirror.

**Settings**

| Setting | Where | Effect |
|---|---|---|
| `MIRROR_BEHAVIOR` | The menu beside **Mirror Orient** | `'mirror'`, `'symmetric'` or `'parallel'` |

### Stray joints

Finds joints that confuse Setup and renames them, so that each rig part name
belongs to one chain. It runs at the start of every Setup run.

**What counts as stray**

| Kind | Example |
|---|---|
| Maya added digits to a name that was already in use | `BN_L_wing_base_jnt1` |
| A chain of one side sits under a joint of the other | `BN_L_finridge_jnt` under `BN_R_fin_jnt` |
| A second chain with the same name, when the other side shows which one is right | Two `BN_L_fin_jnt`, and only one under the parent that mirrors the right side |

**What happens to them**

- They are renamed to `<name>_delN`. Nothing is deleted.
- They are put in the set `rig_tail_review_SET`, so you can check them and
  delete them yourself.
- The joints of an excluded tail are never renamed.

**Limits**

- When two chains have the same valid name and nothing shows which is right,
  Setup leaves that rig part alone, puts both chains in the set and reports the
  run as incomplete. Rename or delete one of them, then run Setup again.

### Roll Chain

Rolls whole chains around their own length, without moving a joint. Use it when
a chain is oriented cleanly but faces the wrong way.

**Where to find it**

| Place | What to use |
|---|---|
| Tail Setup | **Roll Chain (per-tail fix-up)** |

**What you can do**

| To | Do this |
|---|---|
| Choose the chains | Select any joint of each one and click **Select**, or type the names in **Chain** |
| Roll them | Set the angle in **Roll (deg)** and click an arrow. The left arrow rolls by minus the angle, and the right arrow by plus |

It acts at once. **Run Setup** and **Dry Run** don't affect it. One undo
reverses a click, however many chains it rolled.

**Functions** (`rig_tail_setup`)

| Function | What it does |
|---|---|
| `roll_chain(rigname, degrees)` | Rolls the chain of one rig part |

### Geometry during Setup

Changing a bound joint would move the mesh with it. Setup prevents that, and
what it does depends on two options in Tail Builder:

| **Bind Geometry** | **Keep Weights** | What Setup does |
|---|---|---|
| On | On | Keeps the skin and its weights, and makes the new pose the bind pose |
| On | Off | Unbinds the mesh. The next build binds it again, and painted weights are lost |
| Off | Either | Keeps the skin and its weights, and makes the new pose the bind pose |

Setup also clears the stored [rest pose](#terms) of the chains it changes, and
the next build stores the new one.

## Rig features

These are the parts of a built rig. Which ones a tail has depends on the
options it was built with in [Tail Builder](#tail-builder).

### Modes

A mode is a way to control the tail. Each tail has its own mode, and only the
controls of that mode are visible.

**Where to find it**

| Place | What to use |
|---|---|
| Tail Picker | **Switch Mode to**, in the **Modes** panel |
| Channel box | **IKFK Switch** on the tail's controls, or the switch with the tail's name on the cog |

**Modes**

| Mode | How it moves the tail | Built with |
|---|---|---|
| SplineIK | A fixed set of controls at the base, middle and top bends the whole tail | **IK** |
| IK | A row of controls. Each one follows the control before it | **IK** |
| Float | A row of controls that move independently of each other | **IK** |
| FK | The controls rotate the joints. See [Variable FK](#variable-fk) and [Indiv FK](#indiv-fk) | **FK** |

A tail that is built with FK only has one mode and no switch.

**Limits**

- A switch in the channel box changes the mode at once, and the tail moves to
  wherever the new mode's controls are. To hold the pose, see
  [Matching a pose](#matching-a-pose).

**Settings**

| Setting | Where | Effect |
|---|---|---|
| `BUILD_FK`, `BUILD_IK` | **FK** and **IK** in Tail Builder | Decide which modes are built |
| `NUM_CTRL_IK` | **Edit Constants: Number of Controls** | The number of IK and Float controls. The SplineIK controls stay the same |
| `IKFK_MODES_ALL` | **IKFK_MODES** in **Edit Naming: IKFK, Switch, Divider** | The names of the modes. Keep the order, because the build goes by position |

A tail starts in FK if FK is built, and in SplineIK if not.

### Variable FK

A row of FK controls that slide along the tail. Each one bends the joints
around it, so a few controls can pose a long tail.

**Where to find it**

| Place | What to use |
|---|---|
| Tail Builder | **FK** |
| Channel box | **Position** and **Falloff**, on each variable FK control |

**What you can do**

| To | Do this |
|---|---|
| Bend the tail | Rotate a control. The controls after it follow |
| Bend a different part of the tail | Change **Position**. 0 is the base and 10 is the tip |
| Bend a longer or shorter part | Change **Falloff**. A higher value spreads the same bend over more joints |
| Turn the whole tail at its base | Rotate the up-vector control at the base |

**Num Joints** and **Orig Position** are for information only. They show how
many joints the control bends, and where it was built.

**Settings**

| Setting | Where | Effect |
|---|---|---|
| `BUILD_FK` | **FK** in Tail Builder | Builds these controls |
| `NUM_CTRL_FK` | **Edit Constants: Number of Controls** | How many there are |

To learn how the bend is shared out or to change it, read the guide at the top
of [`rig_tail_fk.py`](rigTail/scripts/rig_tail_fk.py).

### Indiv FK

An FK control on every joint, for exact shapes. The controls work together with
the variable FK controls and add to their bend.

**Where to find it**

| Place | What to use |
|---|---|
| Tail Builder | **Indiv FK**. It needs **FK** |

**Limits**

- These controls have no stretch, twist or effect attributes of their own. Use
  the ones on the tail's base control.
- Without Indiv FK, matching an IK pose in FK is close and not exact. See
  [Matching a pose](#matching-a-pose).

**Settings**

| Setting | Where | Effect |
|---|---|---|
| `INDIV_FK` | **Indiv FK** in Tail Builder | Builds these controls. Changing it causes a full teardown |

### Stretch and squash

Makes a tail longer or shorter, and thinner or thicker to match.

**Where to find it**

| Place | What to use |
|---|---|
| Tail Builder | **Stretchy** |
| Channel box | The attributes under STRETCH, on the tail's base control and most of its other controls. The attributes under JNT SCALE are on the base control only |

**Attributes**

| Attribute | Range | What it does |
|---|---|---|
| **Stretch** | -10 to 10 | Changes the length. 10 makes the tail half as long again, and -10 makes it half as long. In the IK modes it moves the controls apart, so the result can differ a little |
| **Squash** | -10 to 10 | Changes the thickness only. Above 0 is thicker |
| **Preserve Volume** | 0 to 1 | How much a longer tail gets thinner, and a shorter one thicker. 0 switches it off |
| **Jnt Scale YZ** and a number | 0.5 to 10 | Multiplies the thickness at that joint |

In the IK modes the tail also stretches when you pull its controls apart. In FK
only **Stretch** changes the length.

**Limits**

- The length stays between 0.1 and 2 times the rest length.
- Without **Stretchy**, a tail keeps its length and stops short of a control
  that is too far away.

**Settings**

| Setting | Where | Effect |
|---|---|---|
| `EFFECTS['stretchy']` | **Stretchy** in Tail Builder | Builds these attributes |

To learn how the length and thickness are worked out or to change that, read
the guide at the top of
[`rig_tail_stretch.py`](rigTail/scripts/rig_tail_stretch.py).

### Twist, roll and offset

Turns a tail around its own length, or slides it along its length. Every tail
has these attributes.

**Where to find it**

| Place | What to use |
|---|---|
| Channel box | The attributes under TWIST, on the tail's base control, and on the SplineIK, IK and Float controls |

**Attributes**

| Attribute | What it does |
|---|---|
| **Twist** | Turns the tail around its length, more toward the tip |
| **Roll** | Turns the whole tail around its length |
| **Offset** | Slides the joints along the tail |

**Limits**

- In the IK modes, Twist and Roll keep the shape of the tail. In FK they turn
  each joint on its own axis, so a bent tail also changes shape.
- Offset follows the curve in the IK modes. In FK it moves the tail as a whole,
  so the two don't match exactly.

### Animation effects

Adds a curl, a wave or noise on top of the pose, in any mode.

**Where to find it**

| Place | What to use |
|---|---|
| Tail Builder | **Wave**, **Curl**, **Noise** and **Loop** |
| Channel box | The attributes under ANIMATION, on the tail's base control |

**Attributes**

| Attribute | What it does |
|---|---|
| **Curl X**, **Curl Y**, **Curl Z** | Rolls the tail up around that axis. The value sets the total bend, whatever the number of joints |
| **Curl Falloff** | Where the bend goes. Higher moves it toward the tip |
| **Wave X**, **Wave Y**, **Wave Z** | The strength of a wave that moves along the tail |
| **Wave Frequency** | How many waves fit along the tail |
| **Wave Speed** | How fast the wave moves. At 0 it stays still |
| **Wave Falloff** | Where the wave is strongest. Higher moves it toward the tip |
| **Noise** | The strength of small random movements |
| **Noise Frequency**, **Noise Speed** | How fast they change |
| **Loop** | Repeats the wave and the noise without a jump |
| **Loop Frame** | The length of one loop, in frames |

**Limits**

- While **Loop** is on, frequency and speed are rounded to whole numbers, so
  that the loop closes.
- **Loop Frame** also changes the speed of the wave and the noise while **Loop**
  is off.
- A joint bends by at most 90 degrees from a curl. On a tail with few joints, a
  strong curl stops growing at the tip. Lower **Curl Falloff** to spread it.

**Settings**

| Setting | Where | Effect |
|---|---|---|
| `EFFECTS` | **Wave**, **Curl**, **Noise** and **Loop** in Tail Builder | Which attributes are built |

On a mirrored pair, the same value on both sides gives a mirrored result. See
[Mirror behavior](#mirror-behavior).

To learn how an effect is built or to add one, read the guide at the top of
[`rig_tail_anim.py`](rigTail/scripts/rig_tail_anim.py).

### Main Controller

Puts one set of attributes on the cog that can drive every tail. Use it to
animate several tails together.

**Where to find it**

| Place | What to use |
|---|---|
| Tail Builder | **Inherit (Attrs from)**, in the **Rig** row. It needs at least two rig parts |
| Channel box of the cog | The attributes under ALL TAILS, and under INHERIT an attribute for each tail, such as **L Tail Inherit** |
| Channel box of a tail | **Attrs from**, under INHERIT |
| Tail Picker | **Attrs from**, in the **Inherit** panel |

**What you can do**

| To | Do this |
|---|---|
| Move several tails with one attribute | Set their **Attrs from** to Cog, then change the attribute under ALL TAILS on the cog |
| Give a tail its own attributes again | Set its **Attrs from** to Base, which is the default |

**Where the values come from**

| **Attrs from** | The tail uses |
|---|---|
| Cog | The ALL TAILS attributes. The same attributes on the tail's own controls have no effect |
| Base | The attributes on its own base control |

Use the **Cog** and **Base** buttons in Tail Picker. **Base** copies the ALL
TAILS values and keys to the tail first, so the tail doesn't move. Once a tail's
**Attrs from** has keys, both buttons set a key at the current frame. If a driven key, a connection, an expression or
an animation layer drives an ALL TAILS attribute, the tail's own attribute follows
the same driver. Changing **Attrs from** in the channel box doesn't copy
anything.

**Limits**

- Every build puts its tails on Base, with the ALL TAILS values and keys copied
  to them first, so nothing moves. A tail that you set to Cog has to be set to
  Cog again after each build, unless its **Attrs from** has keys.
- The mode is never shared. Each tail has its own switch.
- The thickness attributes under JNT SCALE are never shared.
- A build and Remove Rig delete only the attributes Rig Tail makes on the cog.
  Your own stay, with their keys, even with a similar name such as `all_fingers`
  or `hand_override`. The same goes for condition nodes, such as a
  `hand_override_condition`.
- **Base** is refused if one of the tail's own attributes is locked, or driven
  by anything but ordinary keys, because the copy would overwrite it. The
  message says which attribute and what drives it. Unlock the attribute or break
  the connection first.

**Settings**

| Setting | Where | Effect |
|---|---|---|
| `MAIN_CONTROLLER` | **Inherit (Attrs from)** in Tail Builder | Builds the ALL TAILS attributes and the Inherit attributes |

**Functions** (`rig_tail_matchpose`)

| Function | What it does |
|---|---|
| `switch_inherit(rig, cog, key=None)` | Sets a tail's **Attrs from** to Cog (`cog=True`) or Base, as the Picker's buttons do. `rig` is a `RigPart`. `key=None` sets a key if **Attrs from** has keys, and `False` sets none |

To add a shared attribute or to change how the values are chosen, read the guide
at the top of [`rig_tail_ctrlall.py`](rigTail/scripts/rig_tail_ctrlall.py).

### Geometry binding

Binds the mesh of each tail to its BN joints during a build. Two options decide
what happens to a mesh and its weights.

**Where to find it**

| Place | What to use |
|---|---|
| Tail Builder | **Bind Geometry**, and **Weights** in the **Keep** row |

**Options**

| **Bind Geometry** | **Keep Weights** | A mesh that isn't bound | A mesh that is bound |
|---|---|---|---|
| On | On | Is bound | Keeps its weights. Missing BN joints are added with no weight |
| On | Off | Is bound | Is bound again, and painted weights are lost |
| Off | Either | Is left alone | Is left alone |

The rest of a mesh's history, such as a blendShape, is kept with any of these.

Turn **Bind Geometry** off for a mesh that somebody else owns, or one that a
wrap or a blendshape drives. The rig is still built.

**Which mesh belongs to a tail**

The mesh has the rig part's name. The name can have `geo`, `mesh` or `geometry`
added, and a number. For the rig part `L_tail`, examples are `L_tail`,
`L_tail_geo` and `L_tail_01`.

The build finds it in the `geometry` group or at the top level of the scene. At
the top level, a mesh that is already skinned to other joints only is left
alone.

**Limits**

- A joint that is added with no weight doesn't move the mesh until you paint it.
  The window asks before a build does this.
- A mesh in `geometry` that you skinned yourself, such as the body, moves twice
  as far when you move the top group. Move the rig with the root control, or set
  **Relative Space Mode** on the mesh's skinCluster to **Local**. The build does
  that for the meshes it binds, except one that was moved after it was bound.
- Setup follows the same two options. See
  [Geometry during Setup](#geometry-during-setup).

**Settings**

| Setting | Where | Effect |
|---|---|---|
| `BIND_GEOMETRY` | **Bind Geometry** in Tail Builder | Off: no skinCluster on a mesh is changed |
| `KEEP_WEIGHTS` | **Keep Weights** in Tail Builder | Off: the mesh is bound from scratch |

## Animation features

These work on a built tail, also on a referenced rig. [Tail Picker](#tail-picker)
has a button for most of them.

### Matching a pose

Changes the mode without moving the tail. The controls of the new mode are
posed first, so that the joints stay where they are.

**Where to find it**

| Place | What to use |
|---|---|
| Tail Picker | **Match pose when switching**, and **Match Pose to**, in the **Modes** panel |
| Script | `rig_tail_matchpose.match_selected()` |

**What you can do**

| To | Do this |
|---|---|
| Change mode and hold the pose | Tick **Match pose when switching**, then click a mode under **Switch Mode to** |
| Pose the current mode like another mode, without switching | Click that mode under **Match Pose to** |

A match is one undo step. If the tail's **IKFK Switch** has keys, the match keys
every channel it writes: one key on the current frame, and one on the frame
before. The second holds the old motion, so the frames before the match stay as
they were. If the switch has no keys, only channels that are already animated
are keyed.

Every mode uses the up-vector controls and the tail's own **Stretch**, so their
keys after the match were made for the old mode. If the **IKFK Switch** is keyed
to another mode later on, the match holds these channels at the matched pose up
to that frame, and keys their old value there.

**How close the match is**

| From | To | Result |
|---|---|---|
| SplineIK, IK or Float | IK or Float | Exact |
| IK or Float | SplineIK | Exact unless `NUM_CTRL_IK` is higher than the number of main SplineIK controls. Then it is close |
| SplineIK, IK or Float | FK, with Indiv FK built | Exact if the tail's base hasn't moved and it is stretched evenly. Otherwise close |
| SplineIK, IK or Float | FK, without Indiv FK | Close |
| FK | SplineIK, IK or Float | Close. A sharp bend in FK is smoothed |

**Limits**

- Into FK, the match may have to change **Stretch** to get the right length.
  If the tail takes **Stretch** from the cog and other tails need another value,
  the tail's **Attrs from** is set to Base, so that the others don't move.
- If the tail's **IKFK Switch** is locked, or driven by anything but ordinary
  keys, such as a driven key or an animation layer, the match says so and changes
  nothing.
- Any other channel that is locked, or driven by anything but ordinary keys, is
  left alone, with a warning. The tail can then end up away from its pose.
- After the match, the tail can move away from its old motion, up to the next
  keys. Those keys were made for the old mode. Go to each later pose, set it
  again in the new mode, and key it.
- Keys on the up-vector controls or **Stretch** between the match and the next
  mode change stay, and the tail moves towards them. Delete those keys, or set
  them again in the new mode.
- When the switch goes back to a mode that has its own animation, the tail jumps
  to that animation. To go back without a jump, delete the switch's key on that
  frame and match back to the mode there.
- If the **IKFK Switch** has no keys, the match changes the mode for the whole
  shot, and so does any channel without keys. Key the switch before the first
  match in an animated shot.
- If a curve is set to repeat before or after its keys, such as with Cycle, the
  new keys are repeated too, and earlier frames can change. Bake the curve first.
- Matching out of FK needs the rest frames that a build stores in the tail's
  manifest. A tail without them can't match out of FK. The match says so and
  changes nothing.

**Functions** (`rig_tail_matchpose`)

| Function | What it does |
|---|---|
| `match_and_switch(rig, mode, key=None, fit_layout=False)` | Matches one tail and switches it. `rig` is any node of the tail, or a `RigPart`. Raises `ValueError`, and changes nothing, if the switch is locked or driven by anything but ordinary keys |
| `match_selected(mode, key=None, fit_layout=False)` | Does the same for every tail with a selected node, of any character in the scene. If one of them can't be matched, none is switched |
| `can_match(rig, mode, source=None)` | Returns whether a match is possible, whether it is exact, and the reason if not |
| `check_match(rig, mode, source=None)` | Raises the error that `match_and_switch` would raise, and changes nothing |

- `mode` is a mode's name or index.
- `key=None` keys every channel the match writes if the mode switch has keys, and
  otherwise what is already animated. `True` keys every channel, and `False`
  keys nothing. A channel that is keyed also gets a key on the
  frame before, which holds its old value.
- `fit_layout=True` lets a match into variable FK change **Position** and
  **Falloff** too. The result is closer and takes longer.

To learn how a match works or to change it, read the guide at the top of
[`rig_tail_matchpose.py`](rigTail/scripts/rig_tail_matchpose.py).

### Space switching

Changes what a control follows, without moving the control. Use it to leave
the tip of a tail in place while the body moves, or to hold a whole tail still.

**Where to find it**

| Place | What to use |
|---|---|
| [Tail Picker](#tail-picker) | The **Spaces** panel. It shows the first picked tail: a menu for its base control, and one for the tip control of the current mode |
| Channel box | **Space**, on the control, below **IKFK Switch**. This changes the space but doesn't hold the control in place |
| Script | `rig_tail_space.switch_space()` |

**What you can do**

| To | Do this |
|---|---|
| Leave the tip in place | Set the tip control of the tail's current mode to World |
| Hold the whole tail still | Set the base control to World |
| Go back to normal | Pick the first space in the menu. It is the default |
| Follow an object outside the rig, such as a hip joint | Add the object to `SPACES_EXTRA` and rebuild |

A switch is one undo step. If the control's **Space** has keys, the switch keys
every channel it writes: one key on the current frame, and one on the frame
before. The second holds the old motion, so the frames before the switch stay as
they were. If **Space** has no keys, only channels that are already animated are
keyed.

**Controls that can switch**

| Control | Name in the Picker | Built | Spaces, default first |
|---|---|---|---|
| Base control | Base | Always | Cog, Root, World |
| SplineIK top control | Spline top | With IK | Spline, Base, Cog, Root, World |
| Last control of the IK mode | IK tip | With IK | IK, Base, Cog, Root, World |
| Last control of the Float mode | Float tip | With IK | Base, Cog, Root, World |

The FK controls have no spaces of their own. In FK mode, use the base control,
which moves the FK tail too. To leave the tip in place, change to a mode that has
a tip control.

If the IK mode has only one control, that control has no IK space and its
default is Base. Objects from `SPACES_EXTRA` come after World in every list.

**Spaces**

| Space | The control follows |
|---|---|
| Spline | The rotation control in the middle of the spline |
| IK | The IK control before it |
| Base, Cog, Root | The rig control of that name |
| World | Nothing. It stays fixed in the scene |
| An object's name | That object, from `SPACES_EXTRA` |

**Limits**

- The last Float control keeps its position but turns with the new space,
  because its rotation is locked.
- **Stretch** still moves a tip control that is in World.
- [Matching a pose](#matching-a-pose) can move a control that is in World. The
  control stays in that space.
- A control stays in its space, with a warning, if its **Space**, translate or
  rotate is driven by anything but ordinary keys, such as a constraint, a driven
  key or an animation layer, or if its **Space** or translate is locked. The other
  controls still switch.
- After the switch, the control can move away from its old motion, up to the next
  keys. Those keys were made for the old space. Go to each later pose, set it
  again in the new space, and key it.
- If **Space** has no keys, the switch changes the space for the whole shot, and so
  does any channel without keys. Key **Space** before the first switch in an
  animated shot. A curve that is set to repeat has the same limit as in
  [Matching a pose](#matching-a-pose).

**Settings**

| Setting | Where | Effect |
|---|---|---|
| `BUILD_IK` | **IK** in Tail Builder | Off: only the base control can switch |
| `NUM_CTRL_IK` | **Edit Constants: Number of Controls** in Tail Builder | Decides which IK and Float control is the last one |
| `SPACES_EXTRA` | The config file, or a script | Adds each listed object to every space control. An object that isn't in the scene is left out, with a warning in the build log |

A new setting takes effect at the next build, and for `SPACES_EXTRA` a light
rebuild is enough. A rebuild keeps the space each control is in while **Keep
Keys** is on. See [Rebuilding a rig](#rebuilding-a-rig).

**Functions** (`rig_tail_space`)

| Function | What it does |
|---|---|
| `switch_space(space, target=None, key=None)` | Switches the space controls in `target` to `space`, a name or an index. Raises `ValueError`, and changes nothing, if one of them doesn't have that space or if none of them can be switched |
| `space_controls(target=None)` | Returns the space controls in `target` |
| `spaces(ctrl)` | Returns the names of the control's spaces, default first |
| `current_space(ctrl)` | Returns the name of the space the control is in, or `None` if it can't switch |

- `target` is a control, a tail, or a list of them. Without it, the functions
  use the selection. A joint counts as its whole tail, and a control that can't
  switch is ignored.
- `key=None` keys every channel the switch writes if the control's **Space** has
  keys, and otherwise what is already animated. `True` keys every channel, and
  `False` keys nothing. A channel that is keyed also gets a
  key on the frame before, which holds its old value.
- All of them work on a referenced rig, under any namespace.

To learn how a switch works or to change it, read the guide at the top of
[`rig_tail_space.py`](rigTail/scripts/rig_tail_space.py).

### Posing

Selects, resets, mirrors and keys the controls of a tail, and copies poses and
keys from one tail or frame to another.

**Where to find it**

| Place | What to use |
|---|---|
| Tail Picker | The **Controls** and **Pose and Key** panels |
| Script | The functions of `rig_tail_pose`, listed below |

**What you can do**

| To | Do this |
|---|---|
| Put controls back to their default pose | Click **Reset** |
| Copy a pose to the other side | Select controls of one side and click **Mirror** |
| Swap the poses of the two sides | Click **Flip** |
| Put a tail's pose on other tails | Pick the tail and click **Copy** in the **Pose** row. Pick the others and click **Paste** |
| Put a pose on another frame | Click **Copy**, go to the frame and click **Paste** |
| Key controls | Click **Key** |
| Copy keys to another tail or time | Highlight the frames on the time slider with Shift and drag, and click **Copy** in the **Key** row. Pick the tail, go to the first frame and click **Paste** |
| Delete keys | Highlight the frames and click **Delete** |
| Make the keys follow on from base to tip | Set the frames in the box after **Offset** and click **Offset**. Click it again to add more |
| Leave the mode switch out of the Key row | Untick **Key Mode** in the **Modes** panel. It is on by default |
| Add each tail's Inherit to the Key row | Tick **Key Inherit** in the **Inherit** panel. It is off by default |

The Pose and Key buttons act on the selected controls of the picked tails. If
none of their controls is selected, they act on the whole picked tails.

Without highlighted frames, **Copy** and **Delete** in the **Key** row take the
keys of the current frame. A key between two frames belongs to the earlier one.

If you copy one tail, **Paste** puts it on every picked tail. If you copy
several, each one goes back onto itself, or onto the tail of the same name in
another reference.

**What is changed**

| Action | Channels |
|---|---|
| Reset, Mirror, Flip, pose Paste | Every keyable channel except visibility. Keys are set only where there are keys already |
| Key | The same channels, all keyed. They include the space of a control |
| Key Paste | The channels that have copied keys. The copied keys replace those in the frames they cover, and the others stay |
| Key Delete | The same channels as Key. Only keys are deleted |
| Mirror, Flip or pose Paste on a whole tail | The mode too |
| Key Offset | Every keyed channel of the controls. Each control's keys move the number of frames in the box further than those of the control before it |
| The Key row with **Key Mode** on | The mode switch of each tail too, also when only some of its controls are selected. Offset leaves it out |
| The Key row with **Key Inherit** on | Each tail's Inherit too. Offset leaves it out |

**Limits**

- Mirror needs a pair, such as `L_tail` and `R_tail`. A tail in the center is
  skipped, with a warning.
- If a tail takes its attributes from the cog, and Reset, Mirror, Flip or a Paste
  would change one of them, the tail's **Attrs from** is set to Base first. The other
  tails don't move.
- Key and Delete leave out the attributes a tail takes from the cog. Key those on
  the cog.
- Offset keeps the keys of the base control, and of the first control of each
  kind, such as the first IK control, where they are. The SplineIK mid rotation control moves with the mid
  control, and the end up-vector control with the last control of the current
  mode. A negative number of frames moves the tip first.
- Paste gives a tail the copied values as they are, and doesn't mirror them. Use
  Mirror for that.
- A control that the other tail doesn't have is left out of a Paste.
- A Copy in the Key row that finds no keys keeps the keys copied before.
- With the Parallel [mirror behavior](#mirror-behavior), a mirrored attribute
  doesn't give a mirrored result.
- A channel that is locked, or driven by anything but ordinary keys, such as a
  driven key or an animation layer, is left alone, with a warning. The other
  channels are still changed.
- Mirror and Flip are refused, and change nothing, if the two sides aren't mirror
  images of each other at rest. A control that is turned and locked, or driven,
  doesn't count against them.
- If the rotation of an IK control is connected or locked, Mirror and Flip may
  not be able to mirror the end up-vector control, which follows it. They leave
  its position and rotation alone, with a warning.

**Functions** (`rig_tail_pose`)

| Function | What it does |
|---|---|
| `controls(target=None, mode=None)` | Returns the controls in `target` |
| `select(target=None, mode='all', add=False)` | Selects them. `add` keeps the current selection |
| `reset(target=None, mode=None, key=None)` | Puts them back to their default pose |
| `mirror(target=None, mode=None, flip=False, key=None)` | Poses the other side as the mirror image. `flip` swaps the two sides |
| `copy_pose(target=None, mode=None)` | Returns their pose, for `paste_pose` |
| `paste_pose(pose, target=None, mode=None, key=None)` | Puts a copied pose on them |
| `key(target=None, mode=None, switch=False, inherit=False)` | Keys them |
| `copy_keys(target=None, mode=None, frames=None, switch=False, inherit=False)` | Returns their keys, for `paste_keys` |
| `paste_keys(keys, target=None, mode=None, switch=False, inherit=False)` | Puts copied keys on them, from the current frame on |
| `delete_keys(target=None, mode=None, frames=None, switch=False, inherit=False)` | Deletes their keys |
| `offset_keys(target=None, mode=None, step=1)` | Moves their keys later, each control `step` frames further than the one before it |

- `target` is a control, a tail, or a list of them. Without it, the functions
  use the selection. A joint counts as its whole tail. The cog belongs to no
  tail and is ignored.
- `mode` takes whole tails instead: `'all'` for every control, `'base'` for the
  base control, `'active'` for the controls of the current mode, or the name of
  a mode.
- `key=None` keys what is already animated, `True` keys every channel that is
  written, and `False` keys nothing.
- `frames` is the first and last frame, such as `(1, 20)`. Without it, the
  functions use the current frame.
- `switch=True` adds the mode switch of each tail, and `inherit=True` its Inherit.

To learn how a pose is mirrored or pasted, or to change it, read the guide at
the top of [`rig_tail_pose.py`](rigTail/scripts/rig_tail_pose.py).

## Settings

Every setting, where to change it and what it does. Settings can be saved in a
config file and used in another scene.

**Where to find it**

| Place | What to use |
|---|---|
| Tail Builder | The options, the buttons under **Configuration Editor**, and **Load Config** and **Save Config** |
| Tail Setup | The options, and **Load Config** and **Save Config** |
| Script | `rig_tail_constants` |

**What you can do**

| To | Do this |
|---|---|
| Keep the settings for next time | Click **Save Config** and keep the default file. Rig Tail loads it in every new Maya session |
| Use other settings for one scene or show | Click **Save Config** and choose another file. Click **Load Config** to use it |

With Tail Setup and Tail Builder both open, a config that you load in one shows
in the other. **Save Config** saves what is on screen in both.

**Settings**

| Setting | Where | Effect |
|---|---|---|
| **Rig parts** | | |
| `RIGPARTS`, `RIGPARTS_EXCLUDE` | **Edit Rig Parts** | See [Rig parts](#rig-parts) |
| `ROOT` | **Root Name** in Tail Builder | The name of the rig's top group |
| **Tail Builder** | | |
| `BUILD_FK`, `BUILD_IK` | **FK**, **IK** | See [Modes](#modes) |
| `INDIV_FK` | **Indiv FK** | See [Indiv FK](#indiv-fk) |
| `EFFECTS` | **Stretchy**, **Wave**, **Curl**, **Noise**, **Loop** | See [Stretch and squash](#stretch-and-squash) and [Animation effects](#animation-effects) |
| `MAIN_CONTROLLER` | **Inherit (Attrs from)** | See [Main Controller](#main-controller) |
| `BIND_GEOMETRY`, `KEEP_WEIGHTS` | **Bind Geometry**, **Keep Weights** | See [Geometry binding](#geometry-binding) |
| `KEEP_CONSTRAINTS`, `KEEP_KEYS`, `KEEP_SHAPES` | **Keep Constraints**, **Keep Keys**, **Keep Shapes** | See [Rebuilding a rig](#rebuilding-a-rig) |
| **Tail Setup** | | |
| `ORIENT_JOINTS`, `ORIENT_UP_MODE`, `ORIENT_AIM_AXIS`, `ORIENT_UP_AXIS` | Tail Setup | See [Orienting](#orienting) |
| `MIRROR_ORIENT`, `MIRROR_JOINTS`, `MIRROR_SOURCE_SIDE`, `MIRROR_AXIS`, `MIRROR_BEHAVIOR` | Tail Setup | See [Mirroring](#mirroring) and [Mirror behavior](#mirror-behavior) |
| `MIRROR_DRYRUN` | **Dry Run (preview only)** | See [Tail Setup](#tail-setup) |
| **Controls** | | |
| `NUM_CTRL_FK`, `NUM_CTRL_IK` | **Edit Constants: Number of Controls** | The number of controls. See [Variable FK](#variable-fk) and [Modes](#modes) |
| The names that end in `_SZ` | **Edit Constants: Control Size** | The size of each kind of control. With **Keep Shapes** on, only for new controls |
| `PRESERVE_CTRL` | **Preserve** in **Edit Constants: Control Size** | With **Keep Shapes** off, keeps the shape of existing controls of that kind. The size then has no effect on them |
| **Names** | | |
| The naming templates, such as `JOINT` and `CONTROL` | The **Edit Naming** buttons | The names of the nodes. Change them before the first build |
| `IKFK_MODES_ALL` | **Edit Naming: IKFK, Switch, Divider** | The names of the modes |
| **Script or config file only** | | |
| `SPACES_EXTRA` | | See [Space switching](#space-switching) |
| `COLOR_SKELETON`, `BN_COLOR`, `IK_COLOR`, `FK_COLOR` | | Whether the joint chains are colored, and how. The color names are the keys of `COLOR_OVERRIDE` |
| `JOINT_POS_TOLERANCE` | | How far a joint can move and still count as unchanged. See [Rebuilding a rig](#rebuilding-a-rig) |
| `FORCE_REBUILD` | **Force Rebuild** turns it on for one build | Makes a full teardown of every included tail. It is never saved in a config |

**Functions** (`rig_tail_constants`)

| Function | What it does |
|---|---|
| `save_config(filepath=None)` | Saves the settings. Without `filepath`, uses the default file, `CONFIG_FILE` |
| `load_config(filepath=None)` | Loads the settings. A setting that isn't in the file keeps its value, except the `KEEP_KEYS`, `KEEP_CONSTRAINTS` and `KEEP_SHAPES` options, which are then on |
| `get_user_editable_config()` | Returns the settings that a config holds |
| `active_rigparts()` | Returns the rig parts that aren't excluded |
| `effects_enabled()` | Returns whether an animation effect is on |
| `ikfk_mode_index(name)` | Returns the position of a mode, or `None` |
| `ikfk_fk_mode_index()` | Returns the position of the FK mode, or `None` |
| `ikfk_default_index()` | Returns the position of the mode a new rig starts in |
| `update_ikfk_modes(fk, ik)` | Sets the available modes from the build options |
| `rebuild_derived()` | Updates the values that are made from other settings. Call it after you change a mode name or a spline name or size in a script |

`LOADED_CONFIG` is the file that is in use.

## Code reference

For people who change the code or call it from their own tools. How one module
works is in the guide at the top of its file.

### Module map

The tools are in `rigTail/scripts/`, and the tests are in `rigTail/test/`.
Every module is imported under the alias below. The shelf buttons,
**TailReload** included, use the same aliases.

**Tools**

| Module | Alias | What it does |
|---|---|---|
| `rig_tail_chain_spacing` | `rt_chain_spacing` | Works out joint positions for a spacing profile. Doesn't need Maya |
| `rig_tail_chain_build` | `rt_chain` | Creates and re-spaces the joint chains |
| `rig_tail_chain_build_ui` | `rt_chain_ui` | The Joint Chain Builder window |
| `rig_tail_setup` | `rt_setup` | Orients, mirrors and rolls the BN chains |
| `rig_tail_setup_ui` | `rt_setup_ui` | The Tail Setup window |
| `rig_tail` | `rt` | Runs a build |
| `rig_tail_build_ui` | `rt_build_ui` | The Tail Builder window |
| `rig_tail_picker` | `rt_picker` | The Tail Picker window |

**Parts of a build**

| Module | Alias | What it does |
|---|---|---|
| `rig_tail_cleanup` | `rt_cleanup` | Clears the previous build, prepares the scene, and removes a rig |
| `rig_tail_control` | `rt_control` | Makes the controls |
| `rig_tail_curve` | `rt_curve` | Makes the curves, clusters and spline handle |
| `rig_tail_fk` | `rt_fk` | Shares the variable FK rotation out over the joints |
| `rig_tail_stretch` | `rt_stretch` | Stretch and squash |
| `rig_tail_anim` | `rt_anim` | Curl, wave, noise and loop |
| `rig_tail_matrix` | `rt_matrix` | Drives the BN joints from the FK and IK chains |
| `rig_tail_ctrlall` | `rt_ctrlall` | The Main Controller's attributes on the cog |
| `rig_tail_connect` | `rt_connect` | Adds the attributes and mode switches, and connects the parts |
| `rig_tail_layout` | `rt_layout` | Keeps the channel box in order |
| `rig_tail_keep` | `rt_keep` | Sets work on the controls aside during a rebuild, and puts it back |

**Animation, on a built rig**

| Module | Alias | What it does |
|---|---|---|
| `rig_tail_meta` | `rt_meta` | Writes and reads the manifest |
| `rig_tail_matchpose` | `rt_matchpose` | Matches a pose across modes |
| `rig_tail_pose` | `rt_pose` | Selects, resets, mirrors and keys controls, and copies poses and keys |
| `rig_tail_space` | `rt_space` | Builds and changes the space switches |

**Shared helpers**

| Module | Alias | What it does |
|---|---|---|
| `rig_tail_constants` | `rt_constants` | Holds the settings and what the session remembers |
| `rig_tail_naming` | `rt_naming` | Makes names from the templates, and reads them back |
| `rig_tail_maya` | `rt_maya` | Scene operations, node creation and binding |
| `rig_tail_joint` | `rt_joint` | Joint chains |
| `rig_tail_math` | `rt_math` | Vectors, matrices and curves |
| `rig_tail_mirror` | `rt_mirror` | How the two sides of a pair are related |
| `rig_tail_cache` | `rt_cache` | The rig parts list, and what changed since the last build |
| `rig_tail_restpose` | `rt_rest` | The stored rest pose |
| `rig_tail_qt` | `rt_qt` | The Qt version for the windows |
| `logger_config` | (none) | Logging |

### Rig hierarchy

The nodes of a built rig, with the setting each name comes from. `{ROOT}` is
**Root Name** in Tail Builder, and `{rigname}` is the name of the tail. `NN`
counts joints or controls, and `nn` counts variable FK controls.

```
{ROOT}                                      (ROOT_GRP)
├─ geometry                                 (GEOMETRY_GRP)
├─ controls                                 (CONTROL_GRP)
│  └─ root_ctrl                             (ROOT_CTRL)
│     └─ cog_ctrl                           (COG_CTRL)
│        └─ {rigname}_base_ctrl_grp         (BASECTRL_GRP)
│           └─ {rigname}_base_ctrl          (BASECTRL)
│              ├─ FK_{rigname}_root_grp     (CTRLROOT_GRP)
│              │  ├─ {rigname}_NN_ctrl      variable FK
│              │  └─ FK_{rigname}_NN_ctrl   Indiv FK, one inside the other
│              ├─ IK_{rigname}_ik_NN_ctrl
│              ├─ IK_{rigname}_float_NN_ctrl
│              ├─ IK_{rigname}_spline_bot_ctrl
│              ├─ IK_{rigname}_spline_mid_ctrl
│              ├─ IK_{rigname}_spline_mid_rot_ctrl
│              │  └─ IK_{rigname}_spline_top_ctrl
│              └─ {rigname}_upvec_base_ctrl, {rigname}_upvec_end_ctrl
├─ skeleton                                 (SKELETON_GRP)
│  └─ BN_{rigname}_NN_jnt                   (JOINT)
├─ FK_skeleton                              (SKELETON_GRP)
│  └─ FK_{rigname}_grp                      (GROUP)
│     └─ FK_{rigname}_NN_nn_sdk             (SDK_GRP)
│        └─ FK_{rigname}_NN_jnt_sdk         (SDK_JNT)
│           └─ FK_{rigname}_NN_jnt          (JOINT)
├─ IK_skeleton                              (SKELETON_GRP)
│  └─ IK_{rigname}_grp                      (GROUP)
│     └─ IK_{rigname}_NN_jnt                (JOINT)
├─ rig_systems                              (RIG_SYSTEMS_GRP)
└─ clusters                                 (CLUSTERS_GRP)
```

- Every control has a parent group with the same name and `_grp`, left out
  above except on the base control.
- The `_sdk` groups of a joint are inside one another, one for each variable FK
  control.
- From the top level of the scene, a build moves only what belongs to the tails
  it builds: their BN chains into `skeleton`, and the meshes that are skinned to
  those chains into `geometry`. A mesh that other joints drive too is moved, and so
  is a mesh that the build is about to bind.
- Everything else stays where it is: other joints, curves and meshes, and
  referenced meshes. A chain that already has a parent stays under it.
- A build with FK only puts the FK chain under `skeleton`, and makes no
  `FK_skeleton` or `IK_skeleton`.
- You can place the rig in a scene by moving or rotating the top group. The
  tails and their meshes follow it in one piece. To scale the rig, use the root
  control: the IK modes don't follow a scale on the top group.

### Build order

`rig_tail_multiple` runs these phases in order. Each one handles every included
rig part before the next one starts.

| Phase | What happens | Where |
|---|---|---|
| Prepare | The build stops if two chains have one rig part name. Keys and constraints on the controls are set aside. The BN chains go back to their rest pose, and the FK and IK chains are made from them | `rig_tail`, `rig_tail_keep`, `rig_tail_cleanup` |
| Cleanup | Each tail gets a light rebuild or a full teardown | `rig_tail_cleanup`, `rig_tail_cache` |
| Setup | The groups, root and cog are made or reused | `rig_tail_cleanup.setup_rig` |
| Build | The rest pose is stored. Then each tail gets its curves, clusters, controls and stretch nodes | `rig_tail.build_rig_tail` |
| Connect | The attributes, mode switches, spaces, effects and BN joints are connected. The geometry is bound, and the manifest is written | `rig_tail_connect.connect_rig_tail` |
| Layout | Attributes of options that are off are deleted, and the channel box is put in order | `rig_tail_layout` |
| Put back | What was set aside goes back on the controls | `rig_tail_keep` |

The Setup phase of a build isn't Tail Setup, which never runs during a build.

### Module loading

**What each shelf button loads again**

| Button | Loads again | Keeps |
|---|---|---|
| **ChainBuild**, **TailSetup**, **TailBuild**, **TailPicker** | Every `rig_tail*` module except `rig_tail_constants` | The settings, the rig parts list and what the session remembers |
| **TailReload** | Every `rig_tail*` module and `logger_config`. Opens the open windows again | Nothing |

An edit to a module therefore takes effect the next time you open a tool. An
edit to `rig_tail_constants.py` needs **TailReload**.

**Where the code runs from**

- The installer writes the path of the chosen install into each button, and
  puts that folder first on `sys.path`. A button runs its own install, even
  when another copy is installed as a Maya module.
- The installer also writes `rigTail.mod` to `~/Documents/maya/modules/`. That
  makes `import rig_tail` work in the Script Editor.
- The tests come only with **Current (this folder)**. The buttons and
  `rigTail.mod` then add the `test` folder too.

### Maya versions

| Maya | Python | Qt | Binding |
|---|---|---|---|
| 2024 | 3.10.8 | 5.15.2 | PySide2, shiboken2 |
| 2025 | 3.11.4 | 6.5.3 | PySide6, shiboken6 |
| 2026 | 3.11.4 | 6.5.3 | PySide6, shiboken6 |
| 2027 | 3.13.9 | 6.8.3 | PySide6, shiboken6 |

- Import Qt from `rig_tail_qt`, never from PySide. It provides `QtWidgets`,
  `QtCore`, `QtGui` and `wrapInstance`. `QT_BINDING` says which binding is in
  use.
- Some node types have a new name in Maya 2027. Create nodes with
  `rt_maya.create_node`, which picks the right one. To list nodes by type, use
  `rt_cleanup.resolve_node_types`.

### Testing

The tests are for changing the code. An install to a folder leaves them out, so
run them from a checkout. Each test module prints a PASS or FAIL summary.

**Run the suite**

`run_suite.ps1` runs the tests without the Maya window, with one Maya version.
It writes a log for each test and a summary. The `compile` step checks that
every module compiles with that version's Python.

```powershell
rigTail\test\run_suite.ps1 -Version 2024 -Out $env:TEMP\rig_tail_suite\2024
rigTail\test\run_suite.ps1 -Version 2027 -Tests compile,picker -Out $env:TEMP\rig_tail_suite\2027
```

**Test modules**

| Module | What it tests | Scene |
|---|---|---|
| `rig_tail_chain_test` | Joint Chain Builder | `run_math()` needs none and doesn't need Maya. `run_scene()` needs a skeleton |
| `rig_tail_setup_test` | Tail Setup | `run_math()` needs none. `run_scene()` needs a skeleton |
| `rig_tail_build_test` | A built rig | Needs a built rig |
| `rig_tail_ui_sync_test` | Tail Builder and Tail Setup show the same settings, and the question before a build | Makes its own |
| `rig_tail_layout_test` | The order of attributes and tails across rebuilds | Makes its own |
| `rig_tail_removal_test` | Removing a rig, and what a build leaves alone | Makes its own |
| `rig_tail_keep_test` | What a rebuild keeps on the controls, with each **Keep** option on and off | Makes its own |
| `rig_tail_undo_test` | One undo of each window's button | Makes its own |
| `rig_tail_meta_test` | The manifest | Makes its own |
| `rig_tail_matchpose_test` | Matching a pose | Makes its own |
| `rig_tail_pose_test` | Posing | Makes its own |
| `rig_tail_space_test` | Space switching | Makes its own |
| `rig_tail_picker_test` | Tail Picker | Makes its own |

`rig_tail_bench` isn't a test. It times the slow tools on a fixed rig, such as
a build, match and switch, and playback, and compares the results of two runs.
The top of the file says how to run it.

**Run one module**

Every module has `run_all()`. Run the commands below from the repo's top
folder. A module that makes its own scene can run in an open Maya session, or
without the window like this:

```powershell
$env:MAYA_SKIP_USERSETUP_PY = '1'
& "C:\Program Files\Autodesk\Maya2025\bin\mayapy.exe" -c "import sys; sys.path[:0] = ['rigTail/scripts', 'rigTail/test']; import maya.standalone; maya.standalone.initialize(); import rig_tail_meta_test as t; t.run_all()"
```

`rig_tail_picker_test`, `rig_tail_ui_sync_test` and `rig_tail_undo_test` open
windows, so without the Maya window they need `main()` instead. It starts Qt
before Maya:

```powershell
& "C:\Program Files\Autodesk\Maya2025\bin\mayapy.exe" -c "import sys; sys.path[:0] = ['rigTail/scripts', 'rigTail/test']; import rig_tail_picker_test as t; t.main()"
```

The spacing tests run in any Python:

```bash
python -c "import sys; sys.path[:0] = ['rigTail/scripts', 'rigTail/test']; import rig_tail_chain_test as t; t.run_math()"
```

**Write a test**

| Helper | What it's for |
|---|---|
| `rig_tail_test_fixture.build_fixture()` | Opens a new scene, draws joint chains and builds them. Returns each tail's `RigPart` |
| `rig_tail_test_harness` | Tests a real scene, without the Maya window. It renames the scene to a scratch path, so a save can't overwrite the original |

```python
import sys
sys.path.insert(0, r'<repo>/rigTail/test')
import rig_tail_test_harness as mh
mh.start()                        # mh.start(qt=True) for a test that opens windows
mh.open_scene(r'C:/.../my_rig.ma')
import rig_tail_meta as rt_meta
c = mh.Checks('SCENE')
c.check('the scene has tails', len(rt_meta.find_rigs()) > 0)
mh.finish(c)                      # prints the summary, exits 0 or 1
```

**Limits**

- The tests that need a skeleton change it. Open the scene again afterwards.
- In an open Maya session, a test that makes its own scene stops if yours has
  unsaved changes. `force=True` replaces it anyway.

`rig_tail_chain_test.test_containment` fails if another tool's module imports a
`rig_tail_chain*` module, so that Joint Chain Builder can be left out of an
install.

### Shared functions

The functions of the helper modules. The functions of a feature are in that
feature's entry, and every module lists all of its functions at the top of its
file.

#### rig_tail_naming.py

| Function | What it does |
|---|---|
| `fstr(rigname, template, TYPE='', NN='', nn='', TAG='')` | Makes a name from a template |
| `get_rigname(node, template, lenient=False)` | Returns the rig part in a node's name, or `None` |
| `part_owner(rignames)` | Returns a function that finds the rig part a node belongs to |
| `get_index_from_name(node, first=False, underscore=True)` | Returns the number in a name |
| `replace_index_in_name(node, index, underscore=True)` | Changes the number in a name |
| `find_mirror_pairs(rigparts)` | Pairs rig parts by `L_` and `R_` |
| `mirror_partner(rigname, rigparts=None)` | Returns the rig part this one is mirrored from |
| `name_matches_rigname(rigname, name)`, `name_contains_rigname_terms(rigname, name, terms='mesh|geo|geometry')` | Compare a name with a whole rig part name |
| `strip_group_suffix(name)`, `titlecase(text, underscore=True)`, `rename_shapes(node, typ='ctrl', prefix='', suffix='Shape')` | Tidy names |
| `compile_template_to_regex(template, lenient=False)`, `parse_placeholder(raw)` | Turn a template into a pattern |

A template can use `TYPE`, `rigname`, `NN`, `nn`, `TAG`, and the type labels
such as `GRP`, `CTRL` and `JNT`.

#### rig_tail_maya.py

| For | Functions |
|---|---|
| Finding nodes | `existing`, `unique_path`, `leaf`, `is_end_joint`, `is_marked_stray`, `is_geometry`, `get_constraint` |
| Creating and deleting nodes | `create_node`, `current_node_type`, `create_group`, `get_num_cv`, `sdk`, `swap_shapes`, `remove`, `remove_nodes` |
| Parenting and placing | `parent_to`, `is_parent`, `match_transform`, `opm`, `reset_opm`, `reset_transforms` |
| Connections | `ensure_connect`, `break_connection`, `disconnect_all`, `disconnect_nodes`, `curveinfo_consumers` |
| Attributes and channels | `ensure_attr`, `edit_attribute`, `add_attribute_enum`, `set_attr_value`, `remove_attribute`, `attribute_is_reusable`, `attribute_is_proxy`, `set_channel_flags`, `has_non_default_locked_attributes`, `set_joint_channels`, `finalize_joint_channels` |
| Visibility and color | `set_visibility`, `set_curve_visibility`, `set_group_visibility`, `set_joint_color`, `color_skeletons` |
| Binding | `bind_enabled`, `keep_weights`, `bind_geometry`, `bind_at_rest`, `unbind_geometry`, `geometry_transforms`, `geometry_matches_rigname`, `find_geometry_for_rigname`, `report_missing_geometry`, `bind_skincluster`, `unbind_skincluster`, `find_skincluster`, `mesh_skinclusters`, `skinclusters_for_joints`, `skin_influence_indices`, `joints_missing_from_skin`, `add_missing_influences`, `rebaseline_skin` |
| Running a build | `build_performance_scope`, `build_timer`, `timed`, `force_refresh`, `ensure_plugins` |

#### rig_tail_joint.py

| Function | What it does |
|---|---|
| `get_joint_chain(start, end=None)` | Returns the joints of a chain. It stops where the rig part changes |
| `get_joint_position_from_list(joints)` | Returns the world positions of a list of joints |
| `is_equal_joint(joint1, joint2, tolerance=0.1)` | Returns whether two joints have the same position and rotation |
| `set_joint_attributes(joints)` | Stores each joint's place along the chain, from 0 to 1 |

#### rig_tail_math.py

| For | Functions |
|---|---|
| Lists of numbers and points | `linspace`, `cumulative_lengths`, `length_fractions`, `nearest_index` |
| Curves | `clamp_degree`, `clamped_uniform_knots`, `greville_fractions`, `bspline_point`, `bspline_arclength_table`, `bspline_at_arclength` |
| Vectors and matrices | `transform_vector`, `invert_matrix`, `get_vec_length` |
| Positions of nodes | `get_world_pos` |
| Orientation of nodes | `get_local_orientation` |

#### rig_tail_mirror.py

| Function | What it does |
|---|---|
| `rotation_signs(rigname)`, `translation_signs(rigname)` | Return the sign for each axis that makes a pair move as `MIRROR_BEHAVIOR` says |
| `control_signs(rigname)`, `mirrored_matrix(node, signs)` | Give a control on the mirrored side its frame |
| `flip_control_aim(rigname)`, `aim_reversed(rigname)` | Return whether a side's controls or joints aim back up the tail |
| `spline_up_vector()`, `aim_axis()` | Return the up direction of the control rows, and the aim axis |
| `behavior()` | Returns the behavior in use |
| `clear_sign_cache()` | Measures the skeleton again at the next call |

#### rig_tail_cache.py

| Function | What it does |
|---|---|
| `active_parts()`, `excluded_parts()` | Return the included and the excluded rig parts |
| `include_parts(rignames)` | Includes excluded rig parts again |
| `is_built(name)`, `built_parts()` | Return whether a rig part is built, and all that are |
| `standing_parts()` | Returns the built parts that a build leaves alone |
| `scene_order()` | Returns the rig parts in the order the cog lists them |
| `add_part(name, anchor=None)`, `place_index(roster, name, anchor=None, scene=None)`, `order_parts(names)` | Add rig parts without moving the others |
| `validate_cache()`, `validate_cache_structure(fk=None, ik=None)`, `validate_cache_joints(rigname, tol=None)` | Compare the scene and settings with the last build |

#### rig_tail_restpose.py

| Function | What it does |
|---|---|
| `capture_rest_pose(rignames=None)` | Stores the rest pose of joints that have none yet |
| `anchor_rest_pose(rignames)` | Stores where the rig was, for a rest pose that was stored without it |
| `body_frame()` | Returns where the cog is with the root and cog at zero. The rest pose moves with it |
| `rest_matrix(jnt, now=None)`, `rest_matrices(rigname, joints=None)` | Return the stored rest pose where the rig is now |
| `frame_shift(jnt)` | Returns how far that frame moved since the rest pose was stored |
| `base_turn(aim)` | Returns the turn a base control group gets on top of the first joint |
| `rest_positions(rigname, joints)` | Returns the stored positions, where the rig is now |
| `curve_source_positions(rigname, joints)` | Returns the positions to build the IK curve from: the stored ones, or the current ones if none are stored |
| `clear_rest_pose(rignames=None)` | Removes the stored rest pose |

#### rig_tail_meta.py

| Function | What it does |
|---|---|
| `find_rigs(namespace=None)` | Returns a `RigPart` for every tail in the scene, or in one namespace |
| `find_rig(rigname, namespace=None)` | Returns one tail by name. Raises an error if two namespaces have it |
| `rig_from_node(node)` | Returns the tail that a control or joint belongs to |
| `rig_label(rig)` | Returns a tail's name, with its namespace if another tail in the scene has the same name |
| `rig_scale(rig)` | Returns the scale the rig is under |
| `animated(plug)` | Returns whether a channel is driven, and whether by keys on the time slider |
| `blocked_by(plug)` | Returns what keeps a channel from being set, or None. Check it before writing to a control |
| `check_switch(plug)` | Raises `ValueError` if a mode switch is locked or driven by anything but ordinary keys. `set_mode` calls it |
| `copy_channel(src, dst)`, `clear_channel(plug)` | Copy a channel with its keys or driven key, or free it |
| `write_manifest(rigname, fk, ik)`, `remove_manifest(rigname)`, `rename_manifest(old, new)`, `manifest_name(rigname)` | Used by the build to keep the manifest up to date |

A `RigPart` gives you:

| For | Use |
|---|---|
| Its name and place | `rigname`, `namespace`, `side`, `mirror_partner` |
| The controls it shares with the character's other tails | `root`, `cog` |
| Its nodes, base to tip | `nodes(attr)` with the name of a list in the manifest, such as `nodes('ikCtrls')`. Also `controls`, `mode_controls(mode)`, `bn_joints`, `space_ctrls` |
| Its mode | `modes`, `mode()`, `set_mode(mode)`, `mode_index(mode)`, `mode_plug()` |
| Its Inherit flag | `inherits()`, `set_inherit(cog)`, `inherited_dials()`, `inherit_plug()` |

#### rig_tail_ctrlall.py

| Function | What it does |
|---|---|
| `resolved_plug(rigname, attr)` | Returns the plug to read for an attribute. It follows Inherit. Read a shared attribute through it, never from the base control. See [Main Controller](#main-controller) |
| `ikfk_driver(rigname)` | Returns the plug to read for the mode |
| `active()` | Returns whether the Main Controller is built with the current settings |
| `routed_attr_specs(fk, ik, effects=None)` | Returns the attributes that the cog can share, for the effects that are on, or for the `effects` given |

#### rig_tail_layout.py

| Function | What it does |
|---|---|
| `recording()` | Goes around a build, to record the attributes it makes |
| `declare(node, attr)` | Records one attribute. `rt_maya.add_attribute_enum` and `rt_maya.ensure_attr` call it |
| `sweep(skip=())` | Deletes the attributes of options that are off |
| `relay()` | Puts attributes back in order, with their values, keys and connections |

#### logger_config.py

| Function | What it does |
|---|---|
| `logger_setup(name=__name__)` | Returns a module's logger |
| `set_level(level, module=None)`, `reset_levels()` | Change how much is logged, for all modules or one |
| `abort_build(logger, message)` | Stops a build with a message, by raising `RigTailBuildError` |
