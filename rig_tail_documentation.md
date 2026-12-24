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
| Choose which tails to build, and their order | [Rig parts](#rig-parts) | **Edit Rig Parts**, in Tail Setup or Tail Builder |
| Remove a rig | [Removing a rig](#removing-a-rig) | **Remove Rig**, in Tail Builder |
| **Animate** | | |
| Select a tail's controls | [Tail Picker](#tail-picker) | **TailPicker** shelf button |
| Change between SplineIK, IK, Float and FK | [Modes](#modes) | **Modes** in Tail Picker, or the IKFK Switch attribute |
| Change mode and hold the pose | [Matching a pose](#matching-a-pose) | **Match pose when switching** in Tail Picker |
| Leave a tip in place while the body moves | [Space switching](#space-switching) | **Spaces** in Tail Picker |
| Reset, mirror, flip or key a pose | [Posing](#posing) | **Pose** in Tail Picker |
| Make a tail longer, shorter or thicker | [Stretch and squash](#stretch-and-squash) | Channel box of the tail's base control |
| Add curl, wave or noise | [Animation effects](#animation-effects) | Channel box of the tail's base control |
| Pose several tails at once | [Main Controller](#main-controller) | Channel box of the cog, and **Inherit** in Tail Picker |
| **Adjust the setup** | | |
| Turn one tail to face the right way | [Roll Chain](#roll-chain) | **Roll Chain** in Tail Setup |
| Bend a tail with a few sliding controls | [Variable FK](#variable-fk) | **FK** in Tail Builder |
| Keep painted weights through a rebuild | [Geometry binding](#geometry-binding) | **Keep Weights** in Tail Builder |
| Change a name, a default or a control size | [Settings](#settings) | **Configuration Editor** in Tail Builder |

## Terms

| Term | Meaning |
|---|---|
| Rig part | One tail, and everything built for it. Its name is part of the name of every node it owns, such as `L_tail` |
| BN chain | The joints you supply, which the geometry is bound to. Names follow a template, such as `BN_L_tail_00_jnt` |
| End joint | An optional last joint named with `ee`, such as `BN_L_tail_ee_jnt`. It marks the end of the chain and isn't rigged |
| FK chain, IK chain | Copies of the BN chain that the build makes. The controls move these, and the BN chain follows whichever the current mode uses |
| Root, cog, base control | The control hierarchy. The root and the cog are shared by all tails, and each tail has its own base control |
| Dial | An attribute in the channel box that the build adds to a control, such as **Curl X** |
| Light rebuild | A build that keeps the tail's nodes and connects them again. See [Tail Builder](#tail-builder) for when it happens |
| Full teardown | A build that deletes the tail's nodes and makes new ones |
| Rest pose | The BN chain's pose at the first build, stored on the joints. Later builds start from it |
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
  driven, locked or branching. The other listed chains are still built.
- A lower joint count loses the bends between the joints that remain.
- Keep isn't available for a new chain, which has no pattern to keep.

**Settings**

None are saved. The window opens with its default options each time.

**Functions** (`rig_tail_chain_build`)

| Function | What it does |
|---|---|
| `rebuild(root_joint, n, mode='power', param=None, invert=False, snap=True, orient=False, start_joint=None, add_ee=False)` | Re-spaces one chain to `n` joints |
| `rebuild_selected(n, mode='power', param=None, invert=False, snap=True, orient=False, from_selected=False, add_ee=False)` | Does the same for every selected chain |
| `build_new(start, end, n, rigname=None, mode='uniform', param=None, invert=False, orient=False, add_ee=False)` | Creates a chain between two objects |
| `rename_chain(root_joint, rigname)` | Renames one chain and renumbers it from 00 |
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
| Build, or update a rig | Set the options and click **Build Rig** |
| Rebuild every included tail from scratch | Click **Force Rebuild** |
| Delete the rig and keep the skeleton | Click **Remove Rig**. See [Removing a rig](#removing-a-rig) |
| Keep a setup for another scene | Click **Save Config**, and **Load Config** in the other scene |
| Change names, control counts or sizes | Use the buttons under **Configuration Editor**. See [Settings](#settings) |

One undo reverses a whole **Build Rig** or **Force Rebuild** click. On a large
rig the undo can take a while.

**Build options**

| Option | What it builds |
|---|---|
| **FK** | The FK mode. See [Variable FK](#variable-fk) |
| **Indiv FK** | An extra FK control on every joint. See [Indiv FK](#indiv-fk) |
| **IK** | The SplineIK, IK and Float modes. See [Modes](#modes) |
| **Stretchy** | The stretch, squash and thickness dials. See [Stretch and squash](#stretch-and-squash) |
| **Wave**, **Curl**, **Noise**, **Loop** | The dials of that effect. See [Animation effects](#animation-effects) |
| **All Tails (Attrs on Cog)** | One set of dials for all tails. See [Main Controller](#main-controller) |
| **Bind Geometry**, **Keep Weights (skinClusters)** | See [Geometry binding](#geometry-binding) |

FK or IK has to stay ticked.

**Light rebuild or full teardown**

**Build Rig** decides for each tail. It makes a full teardown when any of these
is true, and a light rebuild otherwise:

- The BN chain's joint count or positions changed since the last build.
- `NUM_CTRL_FK`, `NUM_CTRL_IK`, **Indiv FK**, **FK** or **IK** changed since the
  last build.
- The tail wasn't built since Maya started or since you clicked **TailReload**,
  so there is nothing to compare it with.

**What a rebuild keeps**

| | Light rebuild | Full teardown |
|---|---|---|
| Move, rotate and scale of the tail's controls, with their keys | Reset | Reset |
| Dials on the tail's controls, with their keys | Kept | Reset |
| The space each control is in | Kept | Reset |
| Mode | Kept if it is keyed. Otherwise the default mode | The same |
| Root and cog: pose, keys, ALL TAILS dials and Inherit | Kept | Kept |
| Hand-edited control shapes | Kept where **Preserve** is ticked in **Edit Constants: Control Size** | Kept on the root and cog only |
| Painted skin weights | Kept with **Keep Weights** | Kept with **Keep Weights** |

Turning an option off removes its dials and their keys at the next build. The
exception is an excluded tail, which a build doesn't touch.

**Limits**

- A rebuild resets the pose and the keys on a tail's controls, so finish
  building before you animate.
- Undo doesn't bring back the old default of a dial if the build changed it. The
  dial's value does come back. [Posing](#posing)'s **Reset** then uses the new
  default.
- The build stops if two BN chains have the same rig part name, or if an
  included rig part has no joints.
- When the bound geometry has no weights for some of the joints, the window
  asks before it builds. The new joints don't move the mesh until you paint
  them.

**Settings**

The build options, `RIGPARTS` and `ROOT` (**Root Name**) are described under
[Settings](#settings).

**Functions** (`rig_tail`)

| Function | What it does |
|---|---|
| `rig_tail_multiple(root=None, fk=True, ik=True)` | Builds every included rig part. `root` is the name of the rig's top group |
| `rig_tail_single(root=None, fk=True, ik=True, start_jnt=None, end_jnt=None)` | Builds one tail. `root` is its rig part name |
| `rig_tail_selected(root=None, fk=True, ik=True)` | Builds the tails whose first joints are selected |
| `main()` | Opens the window |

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
| **Controls** | Has a button for each control of the first picked tail. Click selects, Shift toggles and Ctrl deselects. Click a row's name to select the row |
| **Modes** | Switches the mode, or poses the current mode to match another. See [Modes](#modes) and [Matching a pose](#matching-a-pose) |
| **Inherit** | Chooses where the tails' dials come from. See [Main Controller](#main-controller) |
| **Pose** | Has **Reset**, **Mirror**, **Flip** and **Key**. See [Posing](#posing) |
| **Spaces** | Has a menu for each control that can switch space. See [Space switching](#space-switching) |

**All Controls**, **Base Control** and **Active Mode** keep those controls of
every picked tail selected, also when you change the mode or pick other tails.
Selecting anything else turns them off.

The Controls, Modes, Pose and Spaces panels show the first picked tail. A panel
is hidden when that tail has nothing to show in it.

Every action is one undo step. It sets keys only on channels that are already
animated, except **Key**, which keys them all.

**Limits**

- The window acts on picked tails only. A selected control of another tail is
  ignored.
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

It opens no window. It leaves commented examples of the chain, setup, build and
test calls in the Script Editor.

**Limits**

- Settings that you changed in a window and didn't save go back to the loaded
  config.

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
| Any name | Finds the BN chain whose joints carry it. `tail` finds `BN_tail_00_jnt`, and not `BN_L_tail_00_jnt` |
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
| `RIGPARTS_EXCLUDE` | The tick boxes in **Edit Rig Parts** | Names the excluded tails |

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
make moves to the top level of the scene first.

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
| `remove_rig(parts=None)` | Removes the named rig parts and takes them off the list. Without `parts`, does what **Remove Rig** does |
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
twist, roll and offset dials the signs that make the pair follow the behavior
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

- These controls have no dials of their own. Use the ones on the tail's base
  control.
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
| Channel box | The dials under STRETCH, on the tail's base control and most of its other controls. The dials under JNT SCALE are on the base control only |

**Dials**

| Dial | Range | What it does |
|---|---|---|
| **Stretch** | -10 to 10 | Changes the length. 10 makes the tail half as long again, and -10 makes it half as long. In the IK modes it moves the controls apart, so the result can differ a little |
| **Squash** | -10 to 10 | Changes the thickness only. Above 0 is thicker |
| **Preserve Volume** | 0 to 1 | How much a longer tail gets thinner, and a shorter one thicker. 0 switches it off |
| **Jnt Scale YZ** and a number | 0.5 to 10 | Multiplies the thickness at that joint |

In the IK modes the tail also stretches when you pull its controls apart. In FK
only the dial changes the length.

**Limits**

- The length stays between 0.1 and 2 times the rest length.
- Without **Stretchy**, a tail keeps its length and doesn't reach a control that
  is too far away.

**Settings**

| Setting | Where | Effect |
|---|---|---|
| `EFFECTS['stretchy']` | **Stretchy** in Tail Builder | Builds the dials |

To learn how the length and thickness are worked out or to change that, read
the guide at the top of
[`rig_tail_stretch.py`](rigTail/scripts/rig_tail_stretch.py).

### Twist, roll and offset

Turns a tail around its own length, or slides it along its length. Every tail
has these dials.

**Where to find it**

| Place | What to use |
|---|---|
| Channel box | The dials under TWIST, on the tail's base control, and on the SplineIK, IK and Float controls |

**Dials**

| Dial | What it does |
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
| Channel box | The dials under ANIMATION, on the tail's base control |

**Dials**

| Dial | What it does |
|---|---|
| **Curl X**, **Curl Y**, **Curl Z** | Rolls the tail up around that axis. The value sets the total bend, whatever the number of joints |
| **Curl Falloff** | Where the bend goes. Higher moves it toward the tip |
| **Wave X**, **Wave Y**, **Wave Z** | The strength of a wave that travels along the tail |
| **Wave Frequency** | How many waves fit along the tail |
| **Wave Speed** | How fast the wave travels. At 0 it stands still |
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
| `EFFECTS` | **Wave**, **Curl**, **Noise** and **Loop** in Tail Builder | Which dials are built |

On a mirrored pair, the same value on both sides gives a mirrored result. See
[Mirror behavior](#mirror-behavior).

To learn how an effect is built or to add one, read the guide at the top of
[`rig_tail_anim.py`](rigTail/scripts/rig_tail_anim.py).

### Main Controller

Puts one set of dials on the cog that can drive every tail. Use it to animate
several tails together.

**Where to find it**

| Place | What to use |
|---|---|
| Tail Builder | **All Tails (Attrs on Cog)**. It needs at least two rig parts |
| Channel box of the cog | The dials under ALL TAILS, and an Inherit attribute for each tail |
| Channel box of a tail | **Inherit** |
| Tail Picker | The **Inherit** panel |

**What you can do**

| To | Do this |
|---|---|
| Move all tails with one dial | Change it under ALL TAILS on the cog |
| Give a tail its own dials | Set its **Inherit** to Base |
| Put it back with the others | Set its **Inherit** to Cog, which is the default |

**Where the values come from**

| **Inherit** | The tail uses |
|---|---|
| Cog | The ALL TAILS dials. The same dials on the tail's own controls have no effect |
| Base | The dials on its own base control |

The Picker's **Base** button copies the ALL TAILS values and keys to the tail
first, so the tail doesn't move. Changing **Inherit** in the channel box doesn't
copy them.

**Limits**

- The mode is never shared. Each tail has its own switch.
- The thickness dials under JNT SCALE are never shared.

**Settings**

| Setting | Where | Effect |
|---|---|---|
| `MAIN_CONTROLLER` | **All Tails (Attrs on Cog)** in Tail Builder | Builds the ALL TAILS dials and the Inherit attributes |

To add a shared dial or to change how the values are chosen, read the guide at
the top of [`rig_tail_ctrlall.py`](rigTail/scripts/rig_tail_ctrlall.py).

### Geometry binding

Binds the mesh of each tail to its BN joints during a build. Two options decide
what happens to a mesh and its weights.

**Where to find it**

| Place | What to use |
|---|---|
| Tail Builder | **Bind Geometry** and **Keep Weights (skinClusters)** |

**Options**

| **Bind Geometry** | **Keep Weights** | A mesh that isn't bound | A mesh that is bound |
|---|---|---|---|
| On | On | Is bound | Keeps its weights. Missing BN joints are added with no weight |
| On | Off | Is bound | Is bound again, and painted weights are lost |
| Off | Either | Is left alone | Is left alone |

Turn **Bind Geometry** off for a mesh that somebody else owns, or one that a
wrap or a blendshape drives. The rig is still built.

**Which mesh belongs to a tail**

The mesh has the rig part's name. The name can have `geo`, `mesh` or `geometry`
added, and a number. For the rig part `L_tail`, examples are `L_tail`,
`L_tail_geo` and `L_tail_01`.

**Limits**

- A joint that is added with no weight doesn't move the mesh until you paint it.
  The window asks before a build does this.
- Setup follows the same two options. See
  [Geometry during Setup](#geometry-during-setup).

**Settings**

| Setting | Where | Effect |
|---|---|---|
| `BIND_GEOMETRY` | **Bind Geometry** in Tail Builder | Off: no skinCluster on a mesh is changed |
| `KEEP_WEIGHTS` | **Keep Weights (skinClusters)** in Tail Builder | Off: the mesh is bound from scratch |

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

A match is one undo step. It sets keys only on channels that are already
animated.

**How close the match is**

| From | To | Result |
|---|---|---|
| SplineIK, IK or Float | IK or Float | Exact |
| IK or Float | SplineIK | Exact unless `NUM_CTRL_IK` is higher than the number of main SplineIK controls. Then it is close |
| SplineIK, IK or Float | FK, with Indiv FK built | Exact if the tail's base hasn't moved and it is stretched evenly. Otherwise close |
| SplineIK, IK or Float | FK, without Indiv FK | Close |
| FK | SplineIK, IK or Float | Close. A sharp bend in FK is smoothed |

**Limits**

- Into FK, the match may have to change the stretch dial to get the right
  length. If the dial comes from the cog and other tails need another value,
  the tail's **Inherit** is set to Base, so that the others don't move.
- A channel that is locked or driven by something else is left alone, with a
  warning.
- A rig that was built by an older version may need one rebuild before it can
  match out of FK. The match says so and changes nothing.

**Functions** (`rig_tail_matchpose`)

| Function | What it does |
|---|---|
| `match_and_switch(rig, mode, key=None, fit_layout=False)` | Matches one tail and switches it. `rig` is any node of the tail, or a `RigPart` |
| `match_selected(mode, key=None, fit_layout=False)` | Does the same for every tail with a selected node |
| `can_match(rig, mode, source=None)` | Returns whether a match is possible, whether it is exact, and the reason if not |

- `mode` is a mode's name or index.
- `key=None` keys what is already animated, `True` keys every channel the match
  writes, and `False` keys nothing.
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
| [Tail Picker](#tail-picker) | The **Spaces** panel. It has a menu for each space control of the first picked tail |
| Channel box | **Space**, on the control. This changes the space but doesn't hold the control in place |
| Script | `rig_tail_space.switch_space()` |

**What you can do**

| To | Do this |
|---|---|
| Leave the tip in place | Set the tip control of the tail's current mode to World |
| Hold the whole tail still | Set the base control to World |
| Go back to normal | Pick the first space in the menu. It is the default |
| Follow an object outside the rig, such as a hip joint | Add the object to `SPACES_EXTRA` and rebuild |

A switch is one undo step. It sets keys only on channels that are already
animated.

**Controls that can switch**

| Control | Name in the Picker | Built | Spaces, default first |
|---|---|---|---|
| Base control | Base | Always | Cog, Root, World |
| SplineIK top control | Spline top | With IK | Spline, Base, Cog, Root, World |
| Last control of the IK mode | IK tip | With IK | IK, Base, Cog, Root, World |
| Last control of the Float mode | Float tip | With IK | Base, Cog, Root, World |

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
- The stretch dial still moves a tip control that is in World.
- [Matching a pose](#matching-a-pose) can move a control that is in World. The
  control stays in that space.
- A channel driven by something else is left alone, with a warning.

**Settings**

| Setting | Where | Effect |
|---|---|---|
| `BUILD_IK` | **IK** in Tail Builder | Off: only the base control can switch |
| `NUM_CTRL_IK` | **Edit Constants: Number of Controls** in Tail Builder | Decides which IK and Float control is the last one |
| `SPACES_EXTRA` | The config file, or a script | Adds each listed object to every space control. An object that isn't in the scene is left out, with a warning in the build log |

A new setting takes effect at the next build, and for `SPACES_EXTRA` a light
rebuild is enough. A light rebuild keeps the space
each control is in, and a full teardown resets it to the default.

**Functions** (`rig_tail_space`)

| Function | What it does |
|---|---|
| `switch_space(space, target=None, key=None)` | Switches the space controls in `target` to `space`, a name or an index. Raises `ValueError`, and changes nothing, if one of them doesn't have that space |
| `space_controls(target=None)` | Returns the space controls in `target` |
| `spaces(ctrl)` | Returns the names of the control's spaces, default first |
| `current_space(ctrl)` | Returns the name of the space the control is in, or `None` if it can't switch |

- `target` is a control, a tail, or a list of them. Without it, the functions
  use the selection. A joint counts as its whole tail, and a control that can't
  switch is ignored.
- `key=None` keys what is already animated, `True` keys every channel the
  switch writes, and `False` keys nothing.
- All of them work on a referenced rig, under any namespace.

To learn how a switch works or to change it, read the guide at the top of
[`rig_tail_space.py`](rigTail/scripts/rig_tail_space.py).

### Posing

Selects, resets, mirrors and keys the controls of a tail.

**Where to find it**

| Place | What to use |
|---|---|
| Tail Picker | The **Controls** and **Pose** panels |
| Script | The functions of `rig_tail_pose`, listed below |

**What you can do**

| To | Do this |
|---|---|
| Put controls back to their default pose | Click **Reset** |
| Copy a pose to the other side | Select controls of one side and click **Mirror** |
| Swap the poses of the two sides | Click **Flip** |
| Key controls | Click **Key** |

The Pose buttons act on the selected controls of the picked tails. If none of
their controls is selected, they act on the whole picked tails.

**What is changed**

| Action | Channels |
|---|---|
| Reset, Mirror, Flip | Every keyable channel except visibility. Keys are set only where there are keys already |
| Key | The same channels, all keyed |
| Mirror or Flip on a whole tail | The mode too |

**Limits**

- Mirror needs a pair, such as `L_tail` and `R_tail`. A tail in the center is
  skipped, with a warning.
- If a tail takes its dials from the cog, and Reset, Mirror or Flip would change
  one of them, the tail's **Inherit** is set to Base first. The other tails
  don't move.
- Key leaves out the dials a tail takes from the cog. Key those on the cog.
- With the Parallel [mirror behavior](#mirror-behavior), a mirrored dial doesn't
  give a mirrored result.
- A channel that is locked or driven by something else is left alone, with a
  warning.

**Functions** (`rig_tail_pose`)

| Function | What it does |
|---|---|
| `controls(target=None, mode=None)` | Returns the controls in `target` |
| `select(target=None, mode='all', add=False)` | Selects them. `add` keeps the current selection |
| `reset(target=None, mode=None, key=None)` | Puts them back to their default pose |
| `mirror(target=None, mode=None, flip=False, key=None)` | Poses the other side as the mirror image. `flip` swaps the two sides |
| `key(target=None, mode=None)` | Keys them |

- `target` is a control, a tail, or a list of them. Without it, the functions
  use the selection. A joint counts as its whole tail. The cog belongs to no
  tail and is ignored.
- `mode` takes whole tails instead: `'all'` for every control, `'base'` for the
  base control, `'active'` for the controls of the current mode, or the name of
  a mode.
- `key=None` keys what is already animated, `True` keys every channel that is
  written, and `False` keys nothing.

To learn how a pose is mirrored or to change it, read the guide at the top of
[`rig_tail_pose.py`](rigTail/scripts/rig_tail_pose.py).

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
| `MAIN_CONTROLLER` | **All Tails (Attrs on Cog)** | See [Main Controller](#main-controller) |
| `BIND_GEOMETRY`, `KEEP_WEIGHTS` | **Bind Geometry**, **Keep Weights (skinClusters)** | See [Geometry binding](#geometry-binding) |
| **Tail Setup** | | |
| `ORIENT_JOINTS`, `ORIENT_UP_MODE`, `ORIENT_AIM_AXIS`, `ORIENT_UP_AXIS` | Tail Setup | See [Orienting](#orienting) |
| `MIRROR_ORIENT`, `MIRROR_JOINTS`, `MIRROR_SOURCE_SIDE`, `MIRROR_AXIS`, `MIRROR_BEHAVIOR` | Tail Setup | See [Mirroring](#mirroring) and [Mirror behavior](#mirror-behavior) |
| `MIRROR_DRYRUN` | **Dry Run (preview only)** | See [Tail Setup](#tail-setup) |
| **Controls** | | |
| `NUM_CTRL_FK`, `NUM_CTRL_IK` | **Edit Constants: Number of Controls** | The number of controls. See [Variable FK](#variable-fk) and [Modes](#modes) |
| The names that end in `_SZ` | **Edit Constants: Control Size** | The size of each kind of control |
| `PRESERVE_CTRL` | **Preserve** in **Edit Constants: Control Size** | Keeps the shape of existing controls at a light rebuild. The size then has no effect on them |
| **Names** | | |
| The naming templates, such as `JOINT` and `CONTROL` | The **Edit Naming** buttons | The names of the nodes. Change them before the first build |
| `IKFK_MODES_ALL` | **Edit Naming: IKFK, Switch, Divider** | The names of the modes |
| **Script or config file only** | | |
| `SPACES_EXTRA` | | See [Space switching](#space-switching) |
| `COLOR_SKELETON`, `BN_COLOR`, `IK_COLOR`, `FK_COLOR` | | Whether the joint chains are colored, and how. The color names are the keys of `COLOR_OVERRIDE` |
| `JOINT_POS_TOLERANCE` | | How far a joint can move and still count as unchanged. See [Tail Builder](#tail-builder) |
| `FORCE_REBUILD` | **Force Rebuild** does this for one build | Rebuilds every included tail from scratch. It is never saved in a config |

**Functions** (`rig_tail_constants`)

| Function | What it does |
|---|---|
| `save_config(filepath=None)` | Saves the settings. Without `filepath`, uses the default file, `CONFIG_FILE` |
| `load_config(filepath=None)` | Loads the settings. A setting that isn't in the file keeps its value |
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
Every module is imported under the alias below, which is also the one that
**TailReload** sets up.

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
| `rig_tail_ctrlall` | `rt_ctrlall` | The Main Controller's dials on the cog |
| `rig_tail_connect` | `rt_connect` | Adds the dials and mode switches, and connects the parts |
| `rig_tail_layout` | `rt_layout` | Keeps the channel box in order |

**Animation, on a built rig**

| Module | Alias | What it does |
|---|---|---|
| `rig_tail_meta` | `rt_meta` | Writes and reads the manifest |
| `rig_tail_matchpose` | `rt_matchpose` | Matches a pose across modes |
| `rig_tail_pose` | `rt_pose` | Selects, resets, mirrors and keys controls |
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

The nodes of a built rig, with the setting that names each one. `{ROOT}` is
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
- A build moves meshes and joints from the top level of the scene into
  `geometry` and `skeleton`. A chain that already has a parent stays under it.
- A build with FK only puts the FK chain under `skeleton`, and makes no
  `FK_skeleton` or `IK_skeleton`.

### Build order

`rig_tail_multiple` runs these phases in order. Each one handles every included
rig part before the next one starts.

| Phase | What happens | Where |
|---|---|---|
| Prepare | The build stops if two chains have one rig part name. The BN chains go back to their rest pose, and the FK and IK chains are made from them | `rig_tail`, `rig_tail_cleanup` |
| Cleanup | Each tail gets a light rebuild or a full teardown | `rig_tail_cleanup`, `rig_tail_cache` |
| Setup | The groups, root and cog are made or reused | `rig_tail_cleanup.setup_rig` |
| Build | The rest pose is stored. Then each tail gets its curves, clusters, controls and stretch nodes | `rig_tail.build_rig_tail` |
| Connect | The dials, mode switches, spaces, effects and BN joints are connected. The geometry is bound, and the manifest is written | `rig_tail_connect.connect_rig_tail` |
| Layout | Dials of options that are off are deleted, and the channel box is put in order | `rig_tail_layout` |

The Setup phase of a build isn't Tail Setup, which never runs during a build.

### Module loading

**What each shelf button loads again**

| Button | Loads again | Keeps |
|---|---|---|
| **ChainBuild**, **TailSetup**, **TailBuild**, **TailPicker** | Every `rig_tail*` module except `rig_tail_constants` | The settings, the rig parts list and what the session remembers |
| **TailReload** | Every `rig_tail*` module and `logger_config` | Nothing |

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
  `QtCore`, `QtGui` and `wrapInstance`, and `QT_BINDING` names the binding.
- Some node types have a new name in Maya 2027. Create nodes with
  `rt_maya.create_node`, which picks the right one. See
  [Node types across Maya versions](#node-types-across-maya-versions).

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
| `rig_tail_ui_sync_test` | Tail Builder and Tail Setup show the same settings | None |
| `rig_tail_layout_test` | The order of dials and tails across rebuilds | Makes its own |
| `rig_tail_removal_test` | Removing a rig, and what a build leaves alone | Makes its own |
| `rig_tail_undo_test` | One undo of each window's button | Makes its own |
| `rig_tail_meta_test` | The manifest | Makes its own |
| `rig_tail_matchpose_test` | Matching a pose | Makes its own |
| `rig_tail_pose_test` | Posing | Makes its own |
| `rig_tail_space_test` | Space switching | Makes its own |
| `rig_tail_picker_test` | Tail Picker | Makes its own |

**Run one module**

Every module has `run_all()`. A module that makes its own scene can run in an
open Maya session or without the window:

```powershell
$env:MAYA_SKIP_USERSETUP_PY = '1'
& "C:\Program Files\Autodesk\Maya2025\bin\mayapy.exe" -c "import sys; sys.path[:0] = ['rigTail/scripts', 'rigTail/test']; import maya.standalone; maya.standalone.initialize(); import rig_tail_meta_test as t; t.run_all()"
```

`rig_tail_picker_test` and `rig_tail_ui_sync_test` open windows, so without the
Maya window they need `main()` instead. It starts Qt before Maya:

```powershell
& "C:\Program Files\Autodesk\Maya2025\bin\mayapy.exe" -c "import sys; sys.path[:0] = ['rigTail/scripts', 'rigTail/test']; import rig_tail_picker_test as t; t.main()"
```

The spacing tests run in any Python, from the repo's top folder:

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

- The tests that need a skeleton change it. Reload the scene afterwards.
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
| Finding nodes | `obj_exists`, `existing`, `unique_path`, `leaf`, `is_end_joint`, `is_marked_stray`, `is_control`, `is_geometry`, `list_hierarchy`, `get_geometry_from_scene`, `get_joints_from_scene`, `get_controls_from_scene`, `get_constraint` |
| Creating and deleting nodes | `create_node`, `current_node_type`, `create_group`, `create_condition`, `create_condition_multi`, `create_curveinfo`, `get_num_cv`, `sdk`, `swap_shapes`, `remove`, `remove_nodes`, `shared_node_names` |
| Parenting and placing | `parent_to`, `is_parent`, `match_transform`, `opm`, `reset_opm`, `reset_transforms` |
| Connections | `ensure_connect`, `break_connection`, `disconnect_all`, `disconnect_nodes`, `curveinfo_consumers` |
| Attributes and channels | `ensure_attr`, `edit_attribute`, `add_attribute_enum`, `set_attr_value`, `remove_attribute`, `attribute_is_reusable`, `attribute_is_proxy`, `set_channel_flags`, `has_non_default_locked_attributes`, `set_joint_channels`, `finalize_joint_channels` |
| Visibility and color | `set_visibility`, `set_transform_visibility`, `set_curve_visibility`, `set_group_visibility`, `set_joint_color`, `color_skeletons` |
| Binding | `bind_enabled`, `keep_weights`, `bind_geometry`, `unbind_geometry`, `unbind_geometry_all`, `geometry_transforms`, `geometry_matches_rigname`, `find_geometry_for_rigname`, `report_missing_geometry`, `bind_skincluster`, `unbind_skincluster`, `find_skincluster`, `skinclusters_for_joints`, `skin_influence_indices`, `joints_missing_from_skin`, `add_missing_influences`, `rebaseline_skin` |
| Running a build | `build_performance_scope`, `build_timer`, `timed`, `force_refresh`, `ensure_plugins` |

#### rig_tail_joint.py

| Function | What it does |
|---|---|
| `get_joint_chain(start, end=None)` | Returns the joints of a chain. It stops where the rig part changes |
| `get_joint_hierarchy(start_jnt, end_jnt=None)` | Returns every joint under a joint, parents first |
| `get_joint_position_from_list(joints)` | Returns the world positions of a list of joints |
| `is_equal_joint(joint1, joint2, tolerance=0.1)` | Returns whether two joints have the same position and rotation |
| `set_joint_attributes(joints)` | Stores each joint's place along the chain, from 0 to 1 |

#### rig_tail_math.py

| For | Functions |
|---|---|
| Lists of numbers and points | `linspace`, `cumulative_lengths`, `length_fractions`, `nearest_index` |
| Curves | `clamp_degree`, `clamped_uniform_knots`, `greville_fractions`, `bspline_point`, `bspline_arclength_table`, `bspline_at_arclength` |
| Vectors and matrices | `transform_vector`, `invert_matrix`, `get_vec_length`, `axis_vector_colinearity` |
| Positions of nodes | `get_world_pos`, `get_local_pos`, `get_local_vec`, `get_local_vec_to_worldspace` |
| Orientation of nodes | `get_axis_orientation`, `get_local_orientation` |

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
| `get_cached_controls_ik(rigname)`, `cache_controls_ik(rigname)`, `clear_control_cache()` | Remember a tail's IK controls during a build |

#### rig_tail_restpose.py

| Function | What it does |
|---|---|
| `capture_rest_pose(rignames=None)` | Stores the rest pose of joints that have none yet |
| `rest_positions(rigname, joints)` | Returns the stored positions |
| `curve_source_positions(rigname, joints)` | Returns the positions to build the IK curve from: the stored ones, or the current ones if none are stored |
| `clear_rest_pose(rignames=None)` | Removes the stored rest pose |

#### rig_tail_meta.py

| Function | What it does |
|---|---|
| `find_rigs(namespace=None)` | Returns a `RigPart` for every tail in the scene, or in one namespace |
| `find_rig(rigname, namespace=None)` | Returns one tail by name. Raises an error if two namespaces have it |
| `rig_from_node(node)` | Returns the tail that a control or joint belongs to |
| `rig_scale(rig)` | Returns the scale the rig is under |
| `copy_channel(src, dst)`, `clear_channel(plug)` | Copy a channel with its keys, or free it |
| `write_manifest(rigname, fk, ik)`, `remove_manifest(rigname)`, `rename_manifest(old, new)`, `manifest_name(rigname)` | Used by the build to keep the manifest up to date |

A `RigPart` gives you:

| For | Use |
|---|---|
| Its name and place | `rigname`, `namespace`, `side`, `mirror_partner` |
| Its nodes, base to tip | `nodes(attr)` with the name of a list in the manifest, such as `nodes('ikCtrls')`. Also `controls`, `mode_controls(mode)`, `bn_joints`, `space_ctrls` |
| Its mode | `modes`, `mode()`, `set_mode(mode)`, `mode_index(mode)`, `mode_plug()` |
| Its Inherit flag | `inherits()`, `set_inherit(cog)`, `inherited_dials()`, `inherit_plug()` |

#### rig_tail_ctrlall.py

| Function | What it does |
|---|---|
| `resolved_plug(rigname, attr)` | Returns the plug to read for a dial. It follows Inherit. See [Reading a routed dial](#reading-a-routed-dial) |
| `ikfk_driver(rigname)` | Returns the plug to read for the mode |
| `active()` | Returns whether the Main Controller is built with the current settings |
| `routed_attr_specs(fk, ik)` | Returns the dials that the cog can share |

#### rig_tail_layout.py

| Function | What it does |
|---|---|
| `recording()` | Goes around a build, to record the attributes it makes |
| `declare(node, attr)` | Records one attribute. `rt_maya.add_attribute_enum` and `rt_maya.ensure_attr` call it |
| `sweep(skip=())` | Deletes the dials of options that are off |
| `relay()` | Puts attributes back in order, with their values, keys and connections |

#### logger_config.py

| Function | What it does |
|---|---|
| `logger_setup(name=__name__)` | Returns a module's logger |
| `set_level(level, module=None)`, `reset_levels()` | Change how much is logged, for all modules or one |
| `abort_build(logger, message)` | Stops a build with a message, by raising `RigTailBuildError` |

## Design notes

Why the code is built the way it is. Each note belongs to one or two modules.

### Design principles

**Pure matrix drive.** BN joints are driven entirely through
`offsetParentMatrix`: a `blendMatrix` between the FK and IK drivers, fed
through `multMatrix` and `composeMatrix` by `rig_tail_matrix`. There are no
constraints and no Euler decomposition, and joint translate, rotate and scale
stay zeroed. Because FK and IK are blended as matrices, mode switching needs
no separate switching network.

**Rebuild-safe by name.** Every node is looked up by its templated name and
reused rather than recreated. `rig_tail_cache` compares the current joints
against the cached ones and decides, per rig part, whether a rebuild needs a
full teardown or only re-wiring. Painted weights survive with
`KEEP_WEIGHTS`, and hand-edited control shapes where `PRESERVE_CTRL` says so.

**A stored rest anchor.** The IK curve is built from a rest pose held by
`rig_tail_restpose` rather than from live joint positions, so repeated
rebuilds reproduce the same rig instead of compounding curve smoothing.

**Stock nodes only.** The whole system is built from nodes that ship with
Maya and wired with `maya.cmds`. The module installs by copying scripts, a
scene opens anywhere Maya does, and every intermediate value stays an
inspectable plug that can be debugged in the Node Editor. The cost is node
count, which scales with controls times joints, so the weighting network is
kept deliberately lean.

**One-way containment.** Joint Chain Builder imports from the core, and no core
module imports it. `rig_tail_chain_test.test_containment` enforces this,
which is what makes the sub-tool removable.

### Teardown decision

`rig_tail_cleanup` and `rig_tail_cache`. The joint cache compares the current
BN chain against the cached one. An unchanged chain takes the light path,
where nodes are found by name and re-wired, while a changed joint count or
position triggers a full teardown of that part. **Force Rebuild** skips the
comparison and tears down unconditionally. It is a per-click action and is
never saved to a config.

Nodes are found by name because the build creates them through
`rt_maya.create_node`, which does nothing when the name is taken. Earlier
builds got that behavior from `createNode(shared=True)`, which also marks
the node shared, and Maya loads shared nodes from a referenced file into the
root namespace, so the second reference of such a rig wired its joints into
the first one's network. The flag cannot be cleared and both teardown paths
reuse nodes, so `remove_shared_nodes` deletes any a part still carries before
the caches are checked, and that part is rebuilt in full.

`rig_tail_cache.active_parts()` returns the included parts in `RIGPARTS`
order, and every phase iterates that rather than `RIGPARTS` itself.

### Joints and the rest anchor

`rig_tail_joint` detects or rebuilds the BN, FK and IK chains, and
`rig_tail_restpose.capture_rest_pose` runs once at build start.

The rest pose exists because the IK curve is built from joint positions, and
a curve fitted to joints that a previous build already smoothed drifts
further with every rebuild. Capturing once and building from the capture
makes repeated rebuilds reproduce the same rig. The store has a second
reader: `rig_tail_cleanup.capture_bn_poses` reads the stored rest first and
falls back to live positions, so it is also what Remove Rig and every rebuild
restore the BN skeleton to. Clearing it while a rig is posed and then
rebuilding would anchor the setup to that pose, so every caller that clears
scopes the clear to what that caller itself moved.

### Curves and clusters

`rig_tail_curve`. The FK curve follows the joints exactly. The IK side is a
pair: a **driver** curve carrying one CV per cluster plus two up-vector CVs,
and a **solver** curve with one CV per joint, which is what the ikHandle
reads. Clusters are IK only, since nothing deforms the FK curve, whose only
job is to give the variable-FK controls positions to read.

The driver curve is deliberately low-resolution, because one CV per control
is what gives each control a single CV to move. It therefore drives the
solver curve as an offset from rest rather than as an absolute position:

```
solver_cv[i] = driver_sample(t_i) + (rest_cv[i] - driver_rest(t_i))
```

The bracketed term is a build-time constant: how far the low-CV driver curve
falls short at that CV. At rest the two cancel, so the solver curve puts the
joints where they belong and its length matches the chain's. Driving absolute
positions instead flattens the tail's base and shortens the curve below the
chain length.

`rest_cv` is not the joint positions. A degree-3 curve does not pass through
its own CVs, so aiming there leaves the spline settling the joints off it.
`solver_curve_cvs` solves for the CVs that place the joints correctly by
fixed-point iteration on the condition that matters. That condition is not
that the curve passes through the joints, but that the joints, placed by
their own bone lengths, land on the joints, since the ikSpline places by
arclength:

```
P = joints
repeat:  P += joints - place_by_arclength(curve(P))
```

Four passes is enough, needs no extra nodes, and only changes what the
constant above aims at. The constant is held in the base control's local
space and multiplied back out through `basectrl.worldMatrix`, so it turns,
scales and travels with the rig.

Because sampling a B-spline at a parameter is a weighted sum of its CVs whose
weights total 1, this reduces to `rest[i] + Σⱼ wᵢⱼ × (control j's
translation)`, which is linear blend skinning for translating influences.

### Controls

`rig_tail_control` builds the root/cog/base hierarchy, the sliding
variable-FK set, and the IK sets (ik, float, spline, up-vector). Controls are
found and reused by name on rebuild. Colors are written on the shape nodes so
a rebuild updates them, and `PRESERVE_CTRL` keeps hand-edited shapes, keyed
per control type.

The SplineIK set is the same controls on fixed tail fractions whatever
`NUM_CTRL_IK` is, and `spline_control_index` maps the clusters onto them.

The up-vector pair takes its position from its cluster handle and its
orientation from `orient_control_aims`, the same frame every other IK control
row gets: +Y down the row, +Z rolled to `spline_up_vector`. A cluster handle
carries no rotation, so matching it for both would leave these world-aligned
on every tail. The pair brackets the chain (base before the first joint, end
past the last) so their shapes offset along the row in local ±Y, signed by
the same `flip_aim` factor the row is aimed with, which keeps both pointing
away from the tail on a mirrored side. The cluster is constrained to the
control with `maintainOffset`, so the handle the twist solver reads keeps its
world-aligned rest and the twist at rest is unchanged.

### Variable FK network

```
weight = max(0, 1 - |joint_pos - ctrl_pos| / falloff)
joint_rotation = rotation * weight / num_joints
```

A symmetric linear tent: full strength under the control, fading to zero at
the edge of the falloff. Dividing by `num_joints` means widening the falloff
spreads the same total bend further rather than adding more of it. A control
also carries the rotation of every control before it, so the chain reads as
FK.

Four nodes per joint per control draw that curve: a `plusMinusAverage` for
`joint_pos - ctrl_pos`, a `multiplyDivide` scaling it by falloff, a
`remapValue` holding the tent, whose `outputMax` carries the `1/num_joints`
normalisation, and a `multiplyDivide` applying the result to the accumulated
rotation. The ramp clamps out-of-range input to zero, so no condition nodes
are needed.

**Two metrics meet here and must not be confused.**

- `position` (0 to 10, base to tip) is animator-facing: a fraction of **tail
  length**, so 5 is halfway down the tail.
- `joint_pos` (0 to 1, base to tip) is what the network compares against: a
  normalised **Greville abscissa**, a fraction of the curve's *parameter*
  range, which is what a `pointOnCurveInfo` needs to land on a given
  joint.

A `remapValue` per control converts the first into the second. Both
`set_curveinfo_fk`, which draws the control, and `falloff_rotation`, which
rotates the joints, read that same output through `control_position_plug`,
which is what keeps a control drawn on the joints it moves. `falloff` stays
in `joint_pos` units, since a width cannot go through a point-wise remap and
joint units are what make `num_joints` consistent.

`connect_twist_roll` builds the FK-side equivalent of the three basectrl
dials that drive the IK spline handle, so twist, roll and offset work in
either mode. FK offset is an approximation, since the IK handle re-samples
joints along the curve and a chain shaped by rotations has no exact analog,
and `offset_unit_scale` converts between the two so the same dial value reads
the same in both modes.

`connect_root_turn` gives the up-vector base control FK's root joint as well.
In IK it twists the root; in FK it turns the root, and with it the whole
tail, so the tail has one handle at its base in every mode, and the control
stays visible in FK. The control's local rotation `M` reaches the joint's own
rotate channels as `C M C⁻¹`, where `C` is the rest relation between the
joint and the control's parent space, measured at build. The rig must
therefore be at rest when it is built. The control's translate does nothing
in FK.

### Stretch network

Global scale acts on both length and thickness, like the stretch. The skeleton groups sit outside
the control hierarchy and are never scaled, so scaling `root_ctrl` (or any
control above the base) by g makes the bones g times longer by translate and
the joints g times thicker by scaleY/Z. The ratio stays pure stretch: IK
divides the curve length by its rest length times g, because the curve grows
with the controls, and both modes multiply g back in for length. A global
scale therefore never reaches the 0.1–2.0 stretch clamp, and IK and FK agree
at any scale. `global_scale_plug` reads g off the part's scale group, which
is scaleConstrained to the base control. The work is split across the
build: `build_stretch` creates the nodes early, and
`connect_stretch_to_joints` wires the basectrl sliders once they exist. The
parent's squash would shear OPM children, so `rig_tail_matrix` cancels it
with a `squashInv` term.

The `stretch` dial takes a different route per mode. FK adds it onto the
ratio directly. The IK ratio is reactive only, so the dial spreads the
controls instead through `connect_stretch_to_ik_controls`: spreading them
grows the driver curve, and the reactive ratio follows the curve on its own.
That keeps the controls sitting on the tail, and it keeps the network
acyclic, because the controls are upstream of the curve that feeds the ratio,
so a control may read the dial and its baked rest but never the curve, its
length or the joints.

All three IK modes share one ratio and one spread factor because they share
one spline, and every set spreads about its own first control. What differs
is how each hierarchy carries the factor, which is decided by a group's
**parent** rather than by its place in the row:

- **Nested** (`spread_nested`): the group hangs off another control of its
  set, so its translate is the segment to that control, and scaling every
  segment lets the DAG accumulate the spread. Covers the whole IK row and
  SplineIK's `bot_sml`, `top` and `top_sml`.
- **Flat** (`spread_flat`, `rest₁ + (restᵢ − rest₁) × factor`): the group
  hangs off the base control, so its translate is already a whole offset and
  scaling it whole would centre the set on the base's origin instead of on
  its anchor. Covers all of Float, whose groups are siblings, and SplineIK's
  `mid_rot`, a sibling of `bot`.

SplineIK's `bot` is its anchor. Its `mid` sits out of the spread entirely: it
is parentConstrained to `bot` and `top`, and those weights carry it
(`weight_mid_to_its_place`). All three sets spread at once with no mode
gating, since only the active mode's controls drive the clusters.

### Reading a routed dial

**Consumers must read the routed value.** `rt_ctrlall.resolved_plug(rigname,
attr)` returns the plug to read, and `rt_ctrlall.ikfk_driver(rigname)`
returns the mode. Reading the plain basectrl attribute bypasses the Inherit
flag silently: the controls still obey it, so only the thing that skipped it
misbehaves.

Builds before v1.1 also routed the mode through the flag, with an ALL IKFK
switch on the cog. The next build of such a scene retires it
(`retire_all_ikfk`): a tail that took its mode from ALL IKFK gets ALL IKFK's
value or keys on its own switch, and one whose flag is keyed gets its mode
baked, stepped, at every frame any of them was keyed. An excluded part keeps
its hidden `{rigname}_ikfk_resolved` driver, fed from its own switch, until it
is rebuilt.

### Effect networks

**Curl** shares one falloff profile between the three axes. Each joint's
share of the bend is `u ** curl_falloff`, normalised by the live sum of those
shares, so a curl value names the **total** wrap of the whole chain
(`CURL_DEGREES_PER_UNIT`, 108, which is three full turns at the top of the
slider) whatever the joint count, and the falloff decides only how that wrap
is spread. A per-joint clamp (`CURL_MAX_JOINT_DEGREES`, 90) keeps the tip
inside the coil, since the profile peaks at the tip and an unclamped last
joint folds out of the spiral. A chain with enough joints spreads the wrap
thinly enough to coil twice, while a sparse one saturates its last joints,
and lowering `curl_falloff` recovers most of the range by spreading the same
total over the whole chain.

Rebuilding an effect over an unchanged rig settles to a pass of queries.
Curl's nodes are created only when absent and connected only when
unconnected, while Wave, Noise and Loop go through `sync_expressions`, which
compares each expression against the code it should hold and rewrites only
what differs. An expression's code is fixed by the rig it describes, so an
unchanged rig wants what is already there. The light teardown therefore
leaves the FX network standing.

### Mirror signs

A frame has six things it could mirror: a rotation about each of its three
axes, and a translation along each. Compare each target axis to the
reflection of its partner's. A rotation mirrors when the two point opposite,
and a translation mirrors when they point the same way. A reflection flips
handedness, so a right-handed frame points an odd number of its axes
opposite: one, or all three. Rotations mirrored plus translations mirrored is
therefore always exactly three, and the behavior decides which three.

`mirror` is Maya's `mirrorJoint -mirrorBehavior`, and it is the default
because everything this rig is posed by is a rotation: curl, wave, noise,
twist and roll, every FK control gizmo, and the spline `mid_rot` control. It
spends its three there. The one dial it costs is `offset`, a slide along the
aim, which a sign covers.

Its price is the reversed aim, which two places are told about rather than
left to discover. The spline IK's advanced twist takes a negative forward
axis (`rig_tail_stretch.build_advanced_twist`), and a translation along the
aim reverses, which `rig_tail_mirror.translation_signs` reports.

Whatever the behavior, `rig_tail_mirror` measures how a pair's chains
actually relate and negates what does not already agree, so curl, wave,
noise, twist, roll and offset obey the behavior on all three axes
(`MIRROR_SLIDERS`). A stored config keeps its own value, so changing the
default does not silently re-orient an existing rig.

The setting and the skeleton can therefore disagree. Nothing the build reads
depends on the setting, since every sign and the spline's forward axis are
measured off the joints, so the rig comes out right either way, and
`rt_mirror.aim_reversed` logs the disagreement.

### Setting up a skeleton

`MIRROR_JOINTS` also owns the target side's **hierarchy**. A mirror writes world
matrices, so a target chain hanging off the wrong parent still lands every
joint in the right place and still reports a successful mirror, while
deforming through the wrong parent. `reconcile_chain_structure` moves each
target chain's root under the counterpart of its source root's parent, so a
pair agrees on structure and not only on where its joints sit. Only that
root moves; whatever hangs below it rides along and is reconciled on its own
turn against its own source, which is what keeps a fix aimed at one part
from tearing a nested part off the rig. A target whose mirrored parent
cannot be named unambiguously is left where it is and reported, because the
source side's own parent is a worse home than the wrong one the chain already has.

The two up modes agree on a `symmetric` pair whose positions are already mirrored.
Elsewhere `best-fit` re-derives a `parallel` pair back to `symmetric`, undoes
a `roll_chain` by exactly the angle rolled, and on a nearly straight chain
falls back to a world axis, which is not mirrored between sides. Use
`best-fit` for the first pass on a raw skeleton and `cascade` from then on.

`MIRROR_DRYRUN` reaches the same verdicts a real run does. Marking clears a
name out of the convention and every stage after it reads the scene by
name, so a preview records the joints it would have marked and the later
stages disregard them: the ambiguity a real run resolves is not reported,
and the chains it goes on to reconcile are not refused.

Marking is scoped by **name, not by the roster**. A joint competing for a
rig part's name blocks that name whether or not the roster lists it: an
unlisted `BN_L_fin_jnt` matching two nodes stops a listed `L_finridge`
reconciling just as surely as a listed one would. Only an *excluded* part
is off limits. An unlisted one was never spoken for.

Renamed, never deleted. A joint that looks like garbage may still carry
skin, a constraint, or unfinished work, and a run is a single undo chunk
holding hundreds of operations. Being wrong costs far more than the
clutter. The rename is reversible, reported, and enough on its own: it
takes the name out of the convention, so a rig part that two chains
answered to resolves to one and the run carries on. Marked nodes go into
`rig_tail_review_SET` for you to delete once satisfied.

A second chain with the same name is marked only when exactly one of them sits
under the parent the mirror describes. With no source side, an unresolvable
mirrored parent or several equally well placed candidates, nothing is marked,
and the part is held back from the run.

### Excluded and standing parts

Some work covers excluded parts too. Anything the cog owns per tail (the IKFK switch,
the dashboard Inherit flag) is still created for excluded parts, because
their rig is still in the scene and still needs those channels. And
`cleanup_rig`'s SDK animation-curve sweep spares the curves whose driven
node belongs to an excluded part (`standing_sdk_curves`).

A built part that is no longer in `RIGPARTS` gets the same protection from a
build (`rt_cache.standing_parts`): its nodes, and the cog attributes they
read, stay until the part is removed. The settings do not change that, so a
standing part keeps its Inherit flag and the ALL TAILS dials it reads even in
a build with the Main Controller off.

### Chain spacing and writing

**Spacing.** Shape is a centripetal Catmull-Rom curve through the chain's own
positions, and distribution is where along that arclength each joint sits.
The profiles are analytic functions of `j/(n-1)`, which makes them
count-independent and idempotent. Catmull-Rom and PCHIP both reproduce their
knots, so Keep at an unchanged count returns the chain untouched, and
re-applying a profile to its own result is a no-op. Shrinking is the one
lossy operation, because curvature between retained joints is unrecoverable
by any algorithm.

Both parametric profiles taper the same way: Power above 1 and Ratio below 1
start with long segments at the base and shorten toward the tip. The taper is
stronger as Power rises and as Ratio drops. Power evaluates `t**(1/k)` to get
there.

**Scene layer.** `rig_tail_chain_build` resolves a selection into chain
specs, guards them, resamples through the spacing layer and writes the
result. Joints are reused in place, so names, rotate orders and custom
attributes survive wherever the count allows. `_ORIGINALS` maps a chain
root's long DAG path to the positions first seen this session, so a sequence
of count changes costs one approximation rather than one per step. It is a
module global, dies on reload, writes nothing to the scene, and re-baselines
when the chain stops matching what was last written.

A skinned, rig-driven, branching or degenerate chain aborts before anything
moves, and each listed chain is guarded on its own, so one bad chain still
leaves the others rebuilt.

The tool writes positions only. Orientation belongs to Setup, and **Orient
joints** is an opt-in convenience that calls `rig_tail_setup.aim_frames`
read-only so the two tools agree. The one other channel a rebuild writes is
the display `radius`, fitted to the new spacing.

### Manifest

Modes are recorded by kind as well as by name (`spline`, `ik`, `float`,
`fk`), because the build gives a mode its behavior by position, so a renamed
mode keeps its kind. `mode_plug()` returns the attribute that decides the
mode: the part's own switch. On a rig built before v1.1 under the Main
Controller and not rebuilt since, it is `cog_ctrl.all_ikfk` while the part
inherits from the cog.

Under the Main Controller, `inherits()` says whether the part takes its dials
from the cog's ALL TAILS, and `inherited_dials()` pairs each base control
dial with the ALL TAILS dial it gives way to, read off the flag's condition
nodes. `set_inherit(False)` moves the part to Base without anything moving:
the ALL TAILS values and keys are copied onto its own dials first.
`set_inherit(True)` puts it back on Cog, taking the ALL TAILS values as they
are. A keyed, driven or locked flag is refused.

Manifest version 2 adds `restFit`: where every SplineIK, IK, Float and
up-vector control, and every cluster pivot, sits relative to its nearest BN
joint at rest, as JSON. An FK pose has no controls of those modes to read,
so `rig_tail_matchpose` places them by these frames when fitting one. They
are measured only when those controls are all at rest; a rebuild over a
posed rig keeps the frames it had. A rig whose manifest predates them needs
one rebuild before it can match out of FK.

Manifest version 3 adds `spaceCtrls`, the controls with a space switch. An
older manifest has none, and `RigPart.space_ctrls` reads it as `[]`.

The writer imports the build modules inside its functions. The reader imports
only Maya and the standard library, and never reads `rig_tail_constants`.
`rig_tail_meta_test.test_reader_containment` holds both rules.

### Fitting a pose

Out of FK is a fit because freely bent joints cannot all lie on a curve shaped
by fewer points. The unknowns are the target controls' world positions and a
tilt for each up-vector control. The spline handle reads its
twist from where the up-vectors' up axes point (Object Rotation Up, start and
end, the handle's `dWorldUpVector` and `dWorldUpVectorEnd`), so each up-vector
turns only about the two axes square to its up axis. A full three-axis turn
leaves the solver a direction it cannot feel: spinning an up-vector about its
own up axis changes nothing, its damping scales with that nothing, and every
step let it drift up to the 30° cap, far enough over a few steps to flip the
twist. The error is each
BN joint's world orientation as a rotation vector, in radians, and its
position, in bone lengths, so a degree of twist counts for about as much as
a sixtieth of a bone. Scored on positions alone, or on points held a bone's
length off each joint, the fit traded twist for position on a long tail and
landed 20° out. The switch is flipped first, so every trial is the rig's own
evaluation; the solver is a dense Levenberg-Marquardt written out in the
module, since an animator's Maya may not ship numpy. Its steps are capped at
two bones per control and 30° per up-vector, and it stops early once a step
gains nothing.

A curled pose gives that fit more than one answer to settle into. Spline IK
slides the joints along the curve by length, so quite different rows of
controls place them nearly as well, and a search started straight at the
pose finds whichever answer its start leans towards: on a mirrored pair of
tails holding mirror-image FK poses, one landed 18° out where its mirror
landed 4° out. No single start avoids this. Starting from the rest frames
carried onto the pose fails on some poses, and starting from a curve solved
onto the joints by linear least squares fails on others, because that solve
has to hold each joint at some point along the curve, and where the joints
end up sitting is part of the answer.

So the fit does not start at the pose. With every target control and
up-vector zeroed, the rig holds its own rest pose, and the answer there is
known exactly: those controls as they stand. The target is then walked from
that pose to the FK pose in `FIT_FROM_FK_STAGES` steps (`_chain_path`): each
BN joint's frame relative to the joint before it is blended, rotation by
slerp, and the frames are chained down the tail, so every pose on the way is
the tail's own bones bent part of the way. Each step starts from the last
step's answer carried along with the tail, each control and up-vector kept
where it was relative to its joint, gets `FIT_FROM_FK_STAGE_ITERATIONS`, and
the last gets the full `FIT_FROM_FK_ITERATIONS`. Each search therefore starts
beside the answer it is after, and the fit follows the one answer joined to
rest, the same for a pose and its mirror image. On six mirrored pose pairs on
a 50-joint tail, at 30° and 45° per control axis, the two sides land on the
same answer in every case. At 45° the worst error is 0.40, where racing the
two starts above reached 0.90 and left the sides up to 10° of bend apart.

A fit takes under a second on the 12-joint fixture and three to four on a
50-joint tail. On the fixture, a smooth FK pose (variable FK) lands
within 0.25% of the tail's length, 2° of bend and 2° of twist at the worst
joint, and within 0.35% and 3° with FK stretched by its dial; a pose with
every joint kinked on its own, within 1.3%, 14° and 10°, which is what the
curve can represent.

Into FK, the length comes first. FK lengthens only through the stretch dial
in effect, the tail's own or, under the Main Controller, the cog's ALL TAILS
dial when the tail inherits from the cog. The matcher solves that dial,
within its limits, for the FK chain to measure what the captured pose does.
A dial shared by several tails is set only when every one of them wants the
same value to within `FIT_LENGTH_AGREE` (0.2%); otherwise setting it would
pop the tails not being matched, so it is left alone, and the tail needing
another length is switched to Base (`RigPart.set_inherit`, nothing moving)
and given it on its own dial. A tail whose Inherit flag is keyed or locked
is left, with a warning. A locked dial, or one driven by anything but a
key, is left alone as well.

Into FK on a rig without Indiv FK, only the variable FK controls can hold
the pose. Each control's rotation, summed with those before it, is shared
out over the joints under its falloff as Euler rotations, which has no
closed-form inverse, so the same solver fits them after the switch. Its
unknowns are those running sums, what each falloff layer receives, rather
than the controls' own values: a control's value turns every layer after
it, so neighbours can trade large opposite rotations at almost no cost and
the fit drifts to thousands of degrees. The fit runs in two stages.

1. **Shape.** Each joint's turn from its parent joint, as a rotation
   vector. A layer turns only the joints under its falloff, almost
   linearly, so this converges from far off: steps are capped at 30°, and
   a running sum of 360° is reached in a dozen of them.
2. **Placement.** Each joint's world orientation, in radians, and its
   position, in bone lengths, so small turns left near the base do not add
   up to a drifting tip.

Scored on world positions alone from the start, a turn near the base of a
long tail swings the tip so far that the fit settles on a wrong branch:
controls at hundreds of degrees and the tip flipped end over end.

The root joint is not fitted. After every trial the up-vector base control,
which turns FK's root, is solved for the root's orientation exactly. A twist
the IK family left on that control, as an FK → IK → FK round trip does,
therefore cannot turn the whole tail away from the pose.

The trials run on a Python model of the chain, not on the rig. A layout fit
takes about 1,500 trials. Evaluated on the rig, each cost a `setAttr` per
control channel and a pull of every joint: 16 s on a 50-joint tail in
mayapy, and more in a dressed scene, where every write dirties everything
under the chain. Only the variable FK controls' rotate, position and falloff
change during a fit, and they reach the joints through a few math nodes on
the SDK groups' rotate channels. `_VariableFk` follows those connections
back from each SDK group once and compiles them into closures; the rest of
the chain is constant local matrices. The same fit then takes about 4 s, and
the time no longer depends on the scene. The answer is written to the rig
once. The model must reproduce the rig's current pose to 1e-5 before it is
used. A node type it does not evaluate, an SDK group with pivots, or a
mismatch sends the fit back to the rig; the reason is in
`_VariableFk.refused`. Should the rig land further off than the model
predicted, a short polish on the rig follows.

FK stretches every bone alike and never moves its root. The target is
therefore the captured pose rebuilt at FK's own bone lengths, once the dial
has set them: every joint's orientation kept, each placed off its parent
where the FK chain places it. A pose stretched unevenly, or one whose length
the dial could not give, keeps its shape and its tip lands short or long by
the difference, where fitting the stretched positions themselves would coil
the chain to reach them. A pose with its base moved lands only as close as
that allows.

The fit starts from the rotations as they are or zeroed, whichever is
closer, and takes about 0.1 s on the 12-joint fixture and half a second on a
49-joint tail. `fit_layout=True` then frees each control's `position` and
`falloff` within their limits. It scores a few starting layouts first: the
animator's, the controls spread evenly with falloffs that overlap, and the
animator's with every falloff widened by half. Each is scored by a
rotation-only fit, and the full fit runs from the best `FIT_LAYOUT_STARTS`
(2) of them. A single start settles near the layout it began from, and a
narrow falloff that leaves joints between controls unable to bend is a
local minimum it cannot leave. This takes about 2–3 s on the fixture and
12–15 s on a 49-joint tail. Layout is off by default because it is the
animator's. On the fixture, an unstretched Float pose lands within 3.6% of
the tail's length and 11° rotating only, 1.2% and 4° with the layout; the
same poses stretched by 8%, within 3.9% and 11°, then 2% and 6°; with every
falloff narrowed to 1, within 5.3% and 14° rotating only, and as close as
the unnarrowed poses with the layout. A variable FK pose taken to Float and
back lands within 0.2% and 2°. On a 49-joint tail, variable FK poses with
running sums up to 360° are found again exactly. A Float pose curled
through up to 270°, its bones stretched and squashed by a third, keeps its
bend to 0.01°, its twist to 7–17°, the twist the spline gives a curled tail
that the controls' falloffs cannot share out, and its joints to within 3.3% of the
tail's length.

The IK family is exact because only cluster positions reach the curve.
Every cluster's own CVs sit at its pivot (the curve doubles its end CVs), so
a control's rotation moves the controls nested under it but never its own
cluster's CVs. The two up-vector controls hang from groups constrained to
the first and last control of each mode, so the matcher records their world
transforms before the switch and restores them after.

### Mirroring a pose

A mirrored pair's control frames are reflections of each other through the
cog's YZ plane, each local axis possibly turned round. With `s` the signs
of the turned axes and `det` their product, a translate along axis k goes
across times `s[k]`, a rotate about it times `s[k]·det`, and scale and dials
unchanged; each Euler factor reflects on its own, so this holds in any
rotate order and keeps a 370° key at 370°. The signs are measured off the
scene at rest, since a posed parent turns its child's frame: `mirror` puts
both tails at rest, measures, restores every channel and only then writes,
with Auto Key off so the round trip leaves no keys. Dials copy unchanged
because the build signs them for `MIRROR_BEHAVIOR` 'mirror' and
'symmetric'; under 'parallel' a copied dial is not its mirror. Naming a
whole tail or a mode copies the mode too, unless the partner's switch also
decides a third tail (ALL IKFK, on a rig built before v1.1). A center tail
has no partner and is skipped with a warning.

### Tail Picker window

The window follows the scene through script jobs
(selection, time, undo, scene changes) and kills them when it closes. It
imports nothing from the build (`rig_tail_picker_test.test_containment`).

`show_ui()` closes any open picker before it opens a new one, and finds it
with `open_pickers()` by the window's object name. A module global cannot
do this, since the `TailPicker` shelf button purges the module before every
launch, and an old window left open would keep its script jobs running.
The installer treats the picker as optional: it owns `rig_tail_picker`,
while the runtime modules it drives are core, since the build writes
through them. Its test, like every test, comes only with an install in
place.

### Settings windows

The Builder and Setup windows each hold part of the shared settings in their
own fields: the Builder its build options and Root Name, Setup its orient and
mirror options. Each writes its fields back on build, run and close. With
both open, either would otherwise write stale fields over a config the other
had loaded, so `rig_tail_build_ui` keeps them in step:

| Function | Called after | Does |
|----------|--------------|------|
| `reload_windows(source)` | Load Config | The other window re-reads its fields |
| `commit_windows(source)` | Save Config, before writing | Every open window writes its fields, so the file holds both windows' unsaved changes |
| `refresh_windows(source)` | Edit Rig Parts, naming edits, a Root Name change, Save Config | The other window redraws its summary (and the Builder its Main Controller box, which needs two parts) |

The windows find each other through `settings_windows()`, by object name
(`BUILDER_NAME`, `SETUP_NAME`). Each `show_ui()` uses it to close its
previous window before opening a new one, for the reason the Picker does:
the shelf buttons purge the module, and its global, before every launch.
The Joint Chain Builder needs none of this, since it reads its settings when
it acts and writes none back, and neither does the Picker, which reads only
the scene.

### Qt versions

No Maya ships both, so the module imports one and falls back to the other.
PySide6 is tried first, because a studio that has pip-installed PySide2 into
a Qt6 Maya would otherwise bind a Qt5 wrapper over a Qt6 runtime, which
crashes rather than raising `ImportError`.

The windows stay binding-agnostic because they use a small surface
(`QtWidgets`, `QtCore.Qt`, `QtGui`'s palette and `wrapInstance`), every name of which is spelled
the same in both, and PySide6 keeps the short enum form (`Qt.AlignCenter`)
alongside the qualified one. `QAction`, which moved from `QtWidgets` to
`QtGui` in Qt6, is not used. Adding a Qt class that differs between versions
is what would break this, so import from here rather than from `PySide*`
directly.

### Node types across Maya versions

Maya 2027 renamed three utility node types the build uses:
`multDoubleLinear` → `multDL`, `addDoubleLinear` → `addDL`, and
`pointMatrixMult` → `pointMatrixMultDL`. Maya 2024 and 2025 know only the old
names. The build spells them the old way, and `create_node` passes them
through `current_node_type`, so each Maya gets its own spelling; created under
the old name, 2027 warns once per node. Typed scans go through
`rig_tail_cleanup.resolve_node_types`, because `cmds.ls(type=<old name>)`
matches nothing on 2027. `NODE_TYPE_ALIASES` holds the renames for both.

`ensure_connect` asks `isConnected` rather than comparing plug names, so a
rebuild over a live rig rewires nothing it already has and prints no
"already connected" warnings.
