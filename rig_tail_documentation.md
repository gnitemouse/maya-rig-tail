# Rig Tail Documentation

Author: Daisy Jane @gnitemouse

Reference for the Rig Tail toolkit: what it builds, how a build runs, and
which constants and functions control each stage. The README covers
installation and day-to-day use.

## Tools

Rig Tail turns a BN joint chain into a spline-driven tail rig with IK/FK
switching. It ships as five shelf buttons over one shared core:

```
[Chain Builder]  ->  [Tail Setup]  ->  [Tail Build]
 joint positions      orient / mirror   the rig
   (optional)           (optional)
```

1. **Tail Build** (`rig_tail` and the build modules) tears down any previous
   rig, then creates joints, curves, controls and node networks, and binds
   the geometry. This is the tool proper.
2. **Tail Setup** (`rig_tail_setup`, `rig_tail_setup_ui`) orients, mirrors
   and rolls the raw skeleton so tails move coherently.
3. **Joint Chain Build** (`rig_tail_chain_*`) creates BN chains and re-spaces
   existing ones at any joint count.
4. **Tail Picker** (`rig_tail_picker`) is the animator's window over a built
   tail, driving the runtime modules.
5. **Tail Reload** re-imports the package.

The handover between the three tools is the BN chain. Chain Build writes
positions, Setup writes orientations, and Build reads both. None of them
stores state in the scene for the next one, which is what lets each be
re-run, skipped or left uninstalled.

The generated hierarchy is listed in the README under
[Rig Hierarchy](README.md#rig-hierarchy).

### Joint Chain Builder

Three layers, split so the math is testable without Maya.

**Window.** `rig_tail_chain_build_ui` is stateless: every option is a widget
read at click time, with no config file and no preferences. What it remembers
is scene state, meaning which chains Select found and which joint of each was
picked.

Spacing math for Joint Chain Build. Imports nothing from Maya, so it runs
under plain Python.

| Function | Purpose |
|----------|---------|
| `resample(source_points, n, mode, param=None, invert=False, snap=True)` | Full pipeline: curve, distribute, sample |
| `distribute(mode, n, param=None, invert=False, source=None)` | Normalised arclength positions for a profile |
| `snap_to_source(u_list, s_hat, tol=SNAP_TOL)` | Snap near-exact matches onto original joints |
| `catmull_rom_knots(points)` / `catmull_rom_eval(points, knots, t)` | Centripetal Catmull-Rom curve |
| `arclength_table(points)` / `eval_at_arclength(...)` | Arclength parameterisation |
| `pchip_tangents(x, y)` / `pchip_eval(x, y, m, xq)` | Monotone interpolation, used by Keep |

The Maya layer for Joint Chain Build: detect, guard, create and write.

| Function | Purpose |
|----------|---------|
| `rebuild(root_joint, n, mode='keep', ...)` | Re-space one chain |
| `rebuild_selected(n, mode='keep', ...)` | Re-space every chain in the selection |
| `build_new(start, end, n, rigname=None, ...)` | Create a chain between two objects |
| `rename_chain(root_joint, new_rigname)` | Move one chain onto a different rig part name |
| `resolve_selection()` | Selection to chain specs, one per chain |
| `chain_root(joint)` | Walk to the root of a joint's chain |
| `clear_cache(root=None)` | Drop the remembered original shape |

### Tail Setup

`rig_tail_setup` orients, mirrors and rolls the BN skeleton before the build.
It is optional and never runs during a build.

A chain's positions are the shape the modeller gave it, so Setup changes how
joints rotate rather than where they sit: orientation is written into
`jointOrient` with `rotate` left at zero, which takes the twist out while the
skeleton still reads as a clean rest pose. `MIRROR_JOINTS` is the one step
that moves joints, and moving them is its purpose.

| Constant | Effect | Positions |
|----------|--------|-----------|
| `ORIENT_JOINTS` | Aim-orient each chain so its up-axis stops twisting from joint to joint. Both sides are oriented from their own geometry. | kept |
| `MIRROR_ORIENT` | Reflect matching `L_`/`R_` pairs' **orientation** across the symmetry plane. | kept |
| `MIRROR_JOINTS` | Reflect matching `L_`/`R_` pairs' **positions**, reconcile the target side's **hierarchy**, and build a target side that has no chain at all. | **moved** |

`ORIENT_JOINTS` runs first, then the mirrors, so a mirror copies a clean
source and one run with several toggles enabled is correct.
`MIRROR_SOURCE_SIDE` (default `R`) picks which side is authored,
`MIRROR_AXIS` is the symmetry-plane normal, and the plane passes through the
world origin. `MIRROR_DRYRUN` previews every batch operation.

The Setup phase: orient, mirror and roll the BN skeleton before the build.

| Function | Purpose |
|----------|---------|
| `setup_tails(root=None, dry_run=None)` | Detect BN chains, run the enabled steps, re-baseline skinned meshes |
| `run_setup(dry_run=None, skip=None)` | Run the enabled batch steps on `JOINTS_BN` |
| `orient_chains(dry_run, skip=None)` | Aim-orient every included chain |
| `mirror_chains(dry_run, do_orient, do_positions, skip=None)` | Mirror orientation and/or positions across pairs |
| `create_missing_chains(dry_run, detected=None, skip=None)` | Build a target side that has no joints |
| `reconcile_chain_structure(dry_run, skip=None)` | Hang each target chain under the mirror of its source's parent |
| `mark_stray_nodes(dry_run, skip=None)` | Rename joints no rig part can own to `<name>_delN` |
| `roll_chain(rigname, degrees)` | Roll one chain about its aim axis |
| `aim_frames(positions, aim_axis, up_axis, up_ref=None)` | Per-joint world frames for a chain |
| `mirror_frames(src_matrices, axis, aim_axis, up_axis)` | Reflect a set of frames across the plane |
| `rignames_from_selection()` / `rigname_from_selection()` | Rig part names for the selected joints |
| `show_joint_orients(show=True)` | Toggle local-axis display on BN joints |
| `find_mirror_pairs(rigparts)` | Pair rig parts by side prefix (re-exported from `rig_tail_naming`) |

### Tail Builder

`rig_tail.build_rig_tail` runs one pipeline per rig part. Each stage below
names the module that owns it and the constants that steer it.

Each opens a single window and holds no state the build reads.

| Module | Entry point | Window |
|--------|-------------|--------|
| `rig_tail_build_ui` | `show_ui()` | Tail Builder: current configuration, build options, and the pop-up editors for RIGPARTS, naming templates and constants |
| `rig_tail_setup_ui` | `show_ui()` | Tail Setup: the three toggles, the axis and behavior dropdowns, and Roll Chain |
| `rig_tail_chain_build_ui` | `show_ui()` | Joint Chain Builder: chain list, joint count, spacing profile |
| `rig_tail_picker` | `show_ui()` | Tail Picker: control buttons, modes, pose actions and spaces, for animating a built tail |

All four take their Qt binding from `rig_tail_qt` and parent to the Maya
main window through `get_maya_window()`.

### Tail Picker

The Tail Picker, the animator's window. It is a thin layer over
`rig_tail_pose`, `rig_tail_matchpose` and `rig_tail_space`, which do the
work and keep the rules, and it reads tails only through their manifests,
so it works on referenced rigs under any namespace.

| Panel | What it does |
|-------|--------------|
| Tails | Every tail in the scene, with Refresh, Select All, Select None and Get from Selected (the tails of the selected controls). The first picked fills the panels below, which hide while none is picked; everything the window does acts on the picked tails only |
| Controls | A button per control of the first picked tail, a row per kind. Click selects, Shift toggles, Ctrl deselects; a row's label picks the row. Buttons light with the scene's selection, and the current mode's rows are marked. All Controls, Base Control and Active Mode are exclusive toggles that keep those controls of every picked tail selected, across a mode switch and a change of tails; another selection turns them off |
| Modes | Switch Mode to, a button per mode, the current one marked: the raw switch, or `match_and_switch` with *Match pose when switching* on (off by default, since a match takes time). Match Pose to does not switch: it poses the current mode's controls to the pose another mode's controls hold, by a raw switch to that mode and `match_and_switch` back. A button is off where no picked tail can be matched from that mode, and its tooltips say when a direction is fitted. The status line says what is being matched while it runs |
| Inherit | Main Controller only. *Dials from* Cog or Base for the picked tails, the shown tail's marked: Cog takes the cog's ALL TAILS values; Base the tail's own, starting from the ALL TAILS values and keys so nothing moves (`RigPart.set_inherit`). The mode is never inherited: every tail switches alone |
| Pose | Reset, Mirror, Flip and Key on the selected controls of the picked tails, or on the picked tails whole when none of theirs is selected. One that changes a dial a tail inherits switches that tail to Base first (see `rig_tail_pose`), and the status line names it |
| Spaces | Each space control's space; picking one calls `switch_space` |

Every action is one undo step and keys only what is already animated. A
refusal from an API shows in the status line and as a warning, never as an
exception out of a button. The window follows the scene through script jobs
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

### Tail Reload

`TailReload` opens no window. It drops every `rig_tail*` module and
`logger_config` from `sys.modules`, re-imports them under the `rt_*` aliases,
and leaves a commented workflow in the Script Editor covering the chain,
setup, build and test calls.

It is the only button that re-imports `rig_tail_constants`, so it is what
picks up an edit to that file without a Maya restart. The trade-off is that
it resets the session state that module carries: the settings edited in the
UI return to the loaded config.

## Rig parts

`RIGPARTS_EXCLUDE` holds rig parts that both the batch Setup operations and
the build skip. In the *Edit Rig Parts* editor, untick a part to exclude it;
it keeps its place in the list.

Excluded names stay in `RIGPARTS`, so they keep their place in the roster,
stay renameable, and still resolve for L/R pairing.

| Phase | An excluded part |
|-------|------------------|
| Setup | Is not oriented, not mirrored and not unbound, so its skin survives a run aimed at another tail. Excluding one side of a pair stops that pair mirroring. |
| Build | Is not torn down and not rebuilt. Its controls, curves, clusters, SDK curves, FX network and geometry bind are left as they are, and its IKFK mode is not reset. |

Two things stay roster-wide. Anything the cog owns per tail (the IKFK switch,
the dashboard Inherit flag) is still created for excluded parts, because
their rig is still in the scene and still needs those channels. And
`cleanup_rig`'s SDK animation-curve sweep spares the curves whose driven
node belongs to an excluded part (`standing_sdk_curves`).

A built part that is no longer in `RIGPARTS` gets the same protection from a
build (`rt_cache.standing_parts`): its nodes, and the cog attributes they
read, stay until the part is removed. The settings do not change that, so a
standing part keeps its Inherit flag and the ALL TAILS dials it reads even in
a build with the Main Controller off.

`rig_tail_single` and `rig_tail_selected` name their parts outright and lift
the exclusion on what they were asked to build, so an explicit request is
never a silent no-op. `rig_tail_multiple` honours the exclusion as it stands.

### Roster order

`RIGPARTS` order is the order the cog lists the tails in. Drag a part in the
editor to move it. Nothing else moves a part:

- Excluding one leaves it in its place.
- **Add** puts a part back in its slot when the cog still has its switch
  (a part that left the list while its rig stands), otherwise after the
  selected part,
  otherwise at the end (`rt_cache.place_index`).
- **Get from Selected Joints** keeps the order of the parts already listed
  and slots the rest (`rt_cache.order_parts`).
- A mirror target Setup adds goes after its source; Rig Selected adds its
  parts the same way (`rt_cache.add_part`).

**Remove** on a part built in the scene asks first and offers Exclude
instead. Confirmed, it removes the part's rig right away (see
[Removing a rig](#removing-a-rig)). A part can still leave the list with its
rig standing, through a loaded config or **Get from Selected Joints**. Its
switch then stays on the cog, and Remove Rig takes it with the rest.

### Removing a rig

`rt_cleanup.remove_rig()` deletes what the build made and leaves the BN
skeleton at its rest pose with the geometry bound to it. What it takes
depends on how it is called (`removal_scope`):

| Call | Takes | Leaves |
|------|-------|--------|
| `remove_rig()`, the **Remove Rig** button | Included parts, and built parts `RIGPARTS` no longer lists | Built parts that are excluded |
| `remove_rig(parts)`, **Remove** in *Edit Rig Parts* | The named parts, which also leave `RIGPARTS`, `RIGPARTS_EXCLUDE` and the cog | Every other built part |

When the last built part goes and other rigging uses the hierarchy, the
hierarchy stays in place with that rigging, the root and the cog. Other rigging
means a node the build did not make under the control, systems or cluster
groups, or a constraint that follows the root or cog. Only the cog's tail
attributes and the groups left empty are taken.

Otherwise the rig hierarchy, root and cog go too. Before they do,
everything under the geometry and skeleton groups, anything else under the
root that the build did not make, and any BN chain elsewhere in the hierarchy
move to the scene root.

The joint lists come from the part's manifest, then the session's cache, then
the scene, so a removal works in a session that never built the rig.

## Skeleton features

### Mirroring

`MIRROR_JOINTS` is the only toggle that creates a chain, because it is the
one that derives the target's positions in full. The other two rewrite joints
that already exist, so an included rig part with no chain is reported
instead.

It also owns the target side's **hierarchy**. A mirror writes world
matrices, so a target chain hanging off the wrong parent still lands every
joint in the right place and still reports a successful mirror, while
deforming through the wrong parent. `reconcile_chain_structure` moves each
target chain's root under the counterpart of its source root's parent, so a
pair agrees on structure and not only on where its joints sit. Only that
root moves; whatever hangs below it rides along and is reconciled on its own
turn against its own source, which is what keeps a fix aimed at one part
from tearing a nested part off the rig. A target whose mirrored parent
cannot be named unambiguously is left where it is and reported — the source
side's own parent is a worse home than the wrong one the chain already has.

### Mirror behavior

`MIRROR_BEHAVIOR` picks how `MIRROR_ORIENT` orients the mirrored side.

| Value | Axes | Rotations mirror | Translations mirror |
|-------|------|------------------|---------------------|
| `mirror` (default) | `-aim -roll -up` | all three | none |
| `symmetric` | `+aim +roll -up` | up | aim, roll |
| `parallel` | `+aim -roll +up` | roll | aim, up |

`aim` runs down the chain (`ORIENT_AIM_AXIS`), `up` is `ORIENT_UP_AXIS`, and
`roll` is the remaining axis.

`symmetric` and `parallel` differ by a 180 degree roll about the aim, so
**Roll Chain** at 180 on the target side converts one into the other for a
single chain. `mirror` reverses the aim, which no roll about it can reach.

### Up mode

`ORIENT_UP_MODE` picks where `ORIENT_JOINTS` takes its up reference. Joint
positions fix the aim, so this decides only the chain's roll about it.

| Value | Up reference | Effect |
|-------|--------------|--------|
| `cascade` (default) | The chain's own first joint as it stands, carried down by parallel transport | Twist goes, and the roll the chain already has is kept, so a mirrored pair stays mirrored and a **Roll Chain** fix-up survives a re-run |
| `best-fit` | The chain's best-fit bend plane normal | Lands a raw skeleton on its own plane in one pass, and overwrites any mirrored or hand-rolled orientation |

The two agree on a `symmetric` pair whose positions are already mirrored.
Elsewhere `best-fit` re-derives a `parallel` pair back to `symmetric`, undoes
a `roll_chain` by exactly the angle rolled, and on a nearly straight chain
falls back to a world axis, which is not mirrored between sides. Use
`best-fit` for the first pass on a raw skeleton and `cascade` from then on.

### Stray joints

`mark_stray_nodes` runs first and renames any joint that carries a rig
part's name but that no rig part can own, to `<name>_delN`. Two kinds:

| Kind | Example | Why it cannot be owned |
|------|---------|------------------------|
| Uniquified | `BN_L_wing_base_jnt1` | Maya appends digits to a name already in use. The naming template is the only lens the tool has and it rejects the trailing digits, so detection cannot see the joint — and a part it cannot see reads as missing, which is what had every run leave one more copy behind. |
| Cross-side | `BN_L_finridge_jnt` under `BN_R_fin_jnt` | The two sides are separate by construction, so a left chain hanging off a right one is damage, not a choice. |
| Misplaced twin | a second `BN_L_fin_jnt`, where the source side puts only one | Two valid chains for one name are normally a choice Setup refuses. They stop being one when the pair settles it: if exactly **one** candidate sits under the parent the mirror describes, the others are somewhere the mirror does not. Left alone when the answer is not unarguable — no source side, an unresolvable mirrored parent, or several candidates equally well placed. |

`MIRROR_DRYRUN` reaches the same verdicts a real run does. Marking clears a
name out of the convention and every stage after it reads the scene by
name, so a preview records the joints it would have marked and the later
stages disregard them: the ambiguity a real run resolves is not reported,
and the chains it goes on to reconcile are not refused.

Marking is scoped by **name, not by the roster**. A joint competing for a
rig part's name blocks that name whether or not the roster lists it: an
unlisted `BN_L_fin_jnt` matching two nodes stops a listed `L_finridge`
reconciling just as surely as a listed one would. Only an *excluded* part
is off limits — an unlisted one was never spoken for.

Renamed, never deleted. A joint that looks like garbage may still carry
skin, a constraint, or unfinished work, and a run is a single undo chunk
holding hundreds of operations — being wrong costs far more than the
clutter. The rename is reversible, reported, and enough on its own: it
takes the name out of the convention, so a rig part that two chains
answered to resolves to one and the run carries on. Marked nodes go into
`rig_tail_review_SET` for you to delete once satisfied.

What is left after that is a genuine ambiguity — two chains both validly
named for one rig part. Setup cannot resolve it: the pick would be
arbitrary, and orienting, reparenting or mirroring the wrong chain of a
pair leaves correct-looking joints on a chain nothing is bound to. That
part is held back from the whole run, as if excluded, and every candidate
goes into the review set. The Setup dialog reports this as an incomplete
run rather than a successful one.

### Roll Chain

`roll_chain` is an interactive per-chain fix-up with no constant. It rolls a
single chain about its aim axis to turn a correctly-oriented but wrong-facing
chain onto the right plane.

### Geometry during Setup

Re-orienting or moving a bound joint would drag the mesh, so affected
geometry is re-baselined onto the new pose afterwards with painted weights
kept, or with `KEEP_WEIGHTS` off, unbound and left for the build to rebind.
With `BIND_GEOMETRY` off there is no rebind to follow, so Setup preserves and
re-baselines regardless. Any stored rest pose is cleared either way, so the
build recaptures it.

## Rig features

### Modes

`rig_tail_connect` is the final wiring phase. It parents the systems into the
hierarchy, creates the switch and channel-box attributes (the per-tail IKFK
switch on the cog, and stretch, twist and FX attributes on the basectrl
proxied onto every control), wires the IKFK mode SDKs that fade constraint
weights and visibility, and hands off to `rig_tail_matrix`, `rig_tail_anim`
and `rig_tail_stretch` before binding geometry.

`IKFK_MODES_ALL` is positional: SplineIK, IK, Float, FK.

### Variable FK

`rig_tail_fk`. N sliding controls whose rotation is distributed to the joints
by position and falloff, after Jeff Brodsky's elephant-trunk rig. Each joint
carries a stack of SDK groups, one per control, receiving the weighted
rotation. A control's Position attribute moves it along the FK curve, and
Falloff widens or narrows the joints it affects.

### Stretch and squash

`rig_tail_stretch`. One stretch ratio, current curve length over cached rest
length, drives Length, which spreads joints along the tail, and Thickness,
which scales BN scaleY/Z by `ratio^-0.5`, blended by `preserveVolume` and
trimmed by `squash`.

### Animation effects

`rig_tail_anim` layers Curl (static, with falloff), Wave (a traveling sine),
Noise (jitter) and Loop (modulo time for seamless cycling). Each writes
per-joint rotations into its own `composeMatrix`, which `rig_tail_matrix`
multiplies into the BN `offsetParentMatrix`, so joints rotate about their own
pivots with their channels untouched. Attribute sources go through
`resolved_plug` so the dashboard can route them.

L/R symmetry comes from `rt_mirror.rotation_signs`.

### Main Controller

On a rig with two or more parts and `MAIN_CONTROLLER` on, `rig_tail_ctrlall`
adds a dashboard to the cog: an ALL TAILS section holding one `all_*` copy of
each routed dial (stretch, twist, animation FX), and an INHERIT section
holding a per-tail flag, `{Tail} Inherit`, choosing those ALL TAILS values
against the tail's own. The flag reads `Cog` or `Base`, naming the control
whose dials count rather than reporting a state, since both sit in the same
channel box. Every control of the tail shows it as `Inherit` under an ALL
TAILS divider. The flag never decides the mode: each tail's own IKFK switch
does, so switching one tail never switches another.

The cog lists the tails' switches and Inherit flags in `RIGPARTS` order.
Maya lists dynamic attributes in creation order and cannot move one, so a
tail added on a light rebuild, a tail moved up the roster, or an option
turned on later is first made at the bottom. The end of every build lays
such a node down again in order (`rig_tail_layout`), with the controls
proxying it, keeping values, keys and connections. While a part is
excluded, its controls proxy the cog and nothing rebuilds them, so the cog
waits as it is until the part is included again. Attributes Rig Tail did
not make stay above the attributes laid down again.

Turning an option off (Stretchy, an effect) deletes its dials from the
controls of every part the build touches, keys and all, as a build from
scratch would not make them: the STRETCH, TWIST, ANIMATION and JNT SCALE
dials, their proxies and dividers, and the joint-scale dials of joints a
chain no longer has (`rig_tail_layout.sweep`). An excluded part keeps its
dials until it is built again. The cog's ALL TAILS copies go the same way
through `cleanup_ctrlall`.

The Main Controller dashboard for rigs with two or more tails.

| Function | Purpose |
|----------|---------|
| `active()` | Whether the dashboard should be built |
| `add_dashboard_to_cog(cog_ctrl, fk, ik)` | Build the ALL TAILS and INHERIT sections |
| `cog_layout(fk, ik)` | The cog's Rig Tail attributes, in channel-box order |
| `add_override_to_control(rigname, control)` | Add the per-tail Inherit proxy, relabeling an older one |
| `build_override_conditions(rigname, fk, ik)` | Condition network routing ALL TAILS against own, per dial |
| `resolved_plug(rigname, attr)` | The plug a consumer must read |
| `ikfk_driver(rigname)` | The mode a consumer must read: the tail's own switch |
| `retire_all_ikfk(cog_ctrl, rebuilt)` | Take a pre-v1.1 ALL IKFK out of a scene, each tail keeping its mode |
| `routed_attr_specs()` / `all_attr(attr)` / `condition_node(...)` / `inherit_nice_name(rigname)` | Dashboard naming helpers |
| `cleanup_ctrlall(fk, ik)` | Remove dashboard nodes for parts that left the roster |

### Geometry binding

`rig_tail_maya`, controlled by two settings.

`BIND_GEOMETRY` decides whether the tool touches skinClusters at all. With it
off, nothing is bound and nothing is unbound, in the build or in Setup, which
suits meshes another department owns, wrap or blendshape setups, and weights
arriving from an imported file. The rig still builds and still drives its
joints.

`KEEP_WEIGHTS` decides what happens when the tool would otherwise unbind. On,
existing skins survive: rig joints are added to the cluster at weight 0 and
painted weights are untouched. Off, the mesh is unbound and rebound from
scratch. It applies only while `BIND_GEOMETRY` is on, since unbinding with no
rebind to follow never happens.

A build that would add rig joints to an already-painted cluster at weight
zero asks for confirmation first.

## Animation features

### Matching a pose

Match and switch. The mode switch is an enum whose set-driven keys snap the
cluster constraints and the BN blend, so switching a posed tail drops it
onto wherever the new mode's controls are. The matcher poses the target
mode's controls to hold the current pose, then writes the switch, as one
undo step. It reads the rig only through `rig_tail_meta`, so it runs in an
animator's session on a referenced rig.

| Function | Purpose |
|----------|---------|
| `match_and_switch(rig, mode, key=None, fit_layout=False)` | Match one tail and switch it; `rig` may be a `RigPart` or any node of the tail |
| `match_selected(mode, key=None, fit_layout=False)` | The same for every tail a selected node belongs to |
| `can_match(rig, mode, source=None)` | Whether a direction is supported, and whether it is exact |
| `set_world`, `write_switch`, `key_written`, `undo_chunk`, `cached` | The writing `rig_tail_space` shares: a control put at a world matrix through its free channels, an enum switch keyed when animated, keys set once at the end, one undo step |

| Direction | Method | Result |
|-----------|--------|--------|
| SplineIK, IK, Float, any pair | Each target control on its cluster's pivot, base to tip; up-vector controls put back after the switch | Exact |
| Into SplineIK at `NUM_CTRL_IK` ≠ 5 | A spline control driving several clusters goes to their mean | Fitted |
| IK family into FK, Indiv FK built | The stretch dial set for the pose's length, then each joint's SDK layer solved for the BN joint's world orientation, base to tip, written to its individual control | Exact with the root unmoved, while the stretch is even along the tail |
| FK into the IK family | Target controls zeroed to the rig's rest pose, then the target walked from that pose to the FK pose in `FIT_FROM_FK_STAGES` steps, each refined by damped least squares from the last step's answer | Fitted |
| IK family into FK, no Indiv FK | The stretch dial set as above, then variable FK rotations fitted to the pose's shape, then to its joints, by the same solver; with `fit_layout`, position and falloff as well, from several starting layouts | Fitted |
| Out of FK on a manifest without rest frames; into FK with no FK controls | | Refused with `NotImplementedError` |

A tail following the cog's ALL switch is switched by writing ALL, which
moves every tail that follows it; all of them are matched in the same call.
`key=None` keys only channels that already carry animation, and the switch
if it does. `key=True` keys everything written, and `key=False` nothing.
Keys are set once, after every channel holds its final value, so a fit's
trial values never reach a curve. Channels driven by anything but an
animCurve are left alone and reported.

### Posing

Everyday pose work: select a tail's controls, reset them, mirror them onto
the partner tail, key them. Like the matcher, it reads the rig only through
`rig_tail_meta`, and each call that writes is one undo step.

| Function | Purpose |
|----------|---------|
| `controls(target=None, mode=None)` | The controls a target names |
| `select(target=None, mode='all', add=False)` | Select them; by default a selected control selects its whole tail |
| `reset(target=None, mode=None, key=None)` | Every channel back to its default: transforms to identity, dials to their creation value |
| `mirror(target=None, mode=None, flip=False, key=None)` | Pose each partner control as the mirror image, or with `flip` swap the two sides |
| `key(target=None, mode=None)` | Key every channel at its current value |

A target is `None` for the selection, a `RigPart`, a node, or a list of
them. A control names itself; a tail, or any other node of one, names every
control. The cog names nothing, since all tails share it. `mode` widens the
target to whole tails: `'all'`, `'base'` (the base control), `'active'`
(the mode each tail is in now), or a mode by index, name or kind. A mode's
controls are `RigPart.mode_controls`: the IK modes list the up-vector pair,
and FK the up-vector base control, which turns FK's root
(`RigPart.root_turn_ctrl`). The channels are every keyable channel
but visibility and the proxies, which would write their master; locked or
driven channels are left and reported. `key` works as in the matcher.

Under the Main Controller, a tail on Cog takes its dials from the cog's ALL
TAILS, and the copies on its base control drive nothing. A `reset` or
`mirror` that would change one of those dials switches the tail to Base
first (`RigPart.set_inherit`, copying the ALL TAILS values and keys so
nothing else moves), so the write lands on that tail alone and every other
tail on Cog stays as it was; a write that changes none of them switches
nothing. `mirror` reads an inheriting source's dials from ALL TAILS, the
values it shows. `key` leaves out the base control's copies of inherited
dials: the shared values are the cog's to key.

### Space switching

Space switching. A control in a space follows that space instead of its rig
parent. A switch holds the control where it stands, in one undo step. The
functions read the rig through its manifest, so they work on a referenced
rig under any namespace.

| Control | Spaces, the default first | Use |
|---------|---------------------------|-----|
| Base control | Cog, Root, World | Hold the whole tail still under a moving cog |
| SplineIK top | Spline, Base, Cog, Root, World | Keep the tip of a SplineIK tail planted while the body moves |
| Last IK control | IK, Base, Cog, Root, World | The same for an IK tail. IK is the control before it in the row |
| Last Float control | Base, Cog, Root, World | The same for a Float tail |

Each space is named after what it follows, and World is the scene's own
world. The default is what the control's group hangs from, so a control in
its default space is the control the rig has without a switch.

A planted control still answers the stretch dial, which moves the control's
group in every space. A match writes the control too, and leaves its space
as it was.

`SPACES_EXTRA` adds nodes outside the rig, such as a body's hip joint, to
every list, each under its short name. A node missing from the scene is left
out with a warning.

| Function | Purpose |
|----------|---------|
| `switch_space(space, target=None, key=None)` | Switch the space controls a target names, by space name or index, holding each where it stands. A control without that space raises `ValueError` before anything is written |
| `space_controls(target=None)` | The space controls a target names: a space control names itself, a tail names all of its space controls |
| `spaces(ctrl)` / `current_space(ctrl)` | A control's spaces, and the one it is in |

How a switch is built and how it runs: the `rig_tail_space.py` module
header.

## Settings

`rig_tail_constants` holds every setting, the session's roster and the
caches. It is data and config helpers only, with no dependency on the modules
that reload around it.

| Group | Constants |
|-------|-----------|
| Roster | `RIGPARTS`, `RIGPARTS_EXCLUDE`, `ROOT` |
| Naming | `JOINT`, `CTRL`, `CTRL_GRP`, `SDK_GRP`, and the rest of the templates |
| Build options | `BUILD_FK`, `BUILD_IK`, `INDIV_FK`, `MAIN_CONTROLLER` |
| Spaces | `SPACES_EXTRA`: nodes outside the rig that every space switch offers (see `rig_tail_space`) |
| Control counts | `NUM_CTRL_FK`, `NUM_CTRL_IK` |
| Modes | `IKFK_MODES_ALL` (positional: SplineIK, IK, Float, FK), `IKFK_SWITCH` |
| Setup | `ORIENT_JOINTS`, `MIRROR_ORIENT`, `MIRROR_JOINTS`, `MIRROR_DRYRUN`, `MIRROR_AXIS`, `MIRROR_SOURCE_SIDE`, `MIRROR_BEHAVIOR`, `ORIENT_AIM_AXIS`, `ORIENT_UP_AXIS`, `ORIENT_UP_MODE` |
| Geometry | `BIND_GEOMETRY`, `KEEP_WEIGHTS`, `JOINT_POS_TOLERANCE` |
| Appearance | `COLOR_OVERRIDE`, `COLOR_SKELETON`, `BN_COLOR`, `IK_COLOR`, `FK_COLOR`, `PRESERVE_CTRL` |
| Effects | `EFFECTS` |

`IKFK_SWITCH` embeds `':'.join(IKFK_MODES)` as its enum string, so
`rebuild_derived()` regenerates it after `IKFK_MODES` changes.
`COLOR_OVERRIDE` maps a name to a Maya override index, 1 to 31.
`PRESERVE_CTRL` is keyed by control type, so shapes can be held per set.

Two effect limits live with the code that applies them, in `rig_tail_anim`:
`CURL_DEGREES_PER_UNIT` and `CURL_MAX_JOINT_DEGREES`. `MIRROR_SLIDERS`, the
list of dials that carry a mirror sign, lives in `rig_tail_mirror`.

Settings round-trip through a JSON config. `FORCE_REBUILD` is deliberately
not loaded, since forcing is a per-click action of the Build UI's button.

| Function | Purpose |
|----------|---------|
| `save_config(path=None)` | Write every user-editable value to JSON |
| `load_config(path=None)` | Read a config and apply it to the module |
| `get_user_editable_config()` | The dict that round-trips through a config |
| `active_rigparts()` | `RIGPARTS` minus `RIGPARTS_EXCLUDE` |
| `effects_enabled()` | Whether any FX option is on |
| `ikfk_mode_index(name)` | Index of a mode in `IKFK_MODES`, or None |
| `ikfk_fk_mode_index()` / `ikfk_default_index()` | The FK slot, and the startup mode |
| `update_ikfk_modes(modes)` | Replace the mode list and rebuild what derives from it |
| `rebuild_derived()` | Regenerate values derived from other constants |

`CONFIG_FILE` is the default path, and `LOADED_CONFIG` names the file
currently in effect.

## Code reference

### Module map

The tools live in `rigTail/scripts/`. The modules named `*_test` and
`rig_tail_test_fixture` live in `rigTail/test/` (see Testing).

Tail Build:

| Module | Alias | Role |
|--------|-------|------|
| `rig_tail` | `rt` | Entry points and build orchestration |
| `rig_tail_build_ui` | `rt_build_ui` | Tail Builder window |
| `rig_tail_cleanup` | `rt_cleanup` | Teardown and build-structure setup |
| `rig_tail_control` | `rt_control` | Control curves, colors, shapes |
| `rig_tail_curve` | `rt_curve` | Curves, spline handles, clusters |
| `rig_tail_fk` | `rt_fk` | Variable FK with SDK groups |
| `rig_tail_stretch` | `rt_stretch` | Stretch and squash |
| `rig_tail_connect` | `rt_connect` | Switching, attributes, final wiring |
| `rig_tail_anim` | `rt_anim` | Curl, wave, noise and loop FX |
| `rig_tail_ctrlall` | `rt_ctrlall` | Main Controller dashboard |
| `rig_tail_build_test` | `rt_build_test` | Diagnostics for a built rig |
| `rig_tail_meta_test` | `rt_meta_test` | Tests for the rig manifest |
| `rig_tail_matchpose_test` | `rt_matchpose_test` | Specification for match and switch |
| `rig_tail_pose_test` | `rt_pose_test` | Tests for select, reset, mirror and key |
| `rig_tail_space_test` | `rt_space_test` | Specification for space switching |
| `rig_tail_picker_test` | `rt_picker_test` | Tests for the Tail Picker's wiring |
| `rig_tail_test_fixture` | `rt_fixture` | Synthetic chains and a fresh build for tests |

Tail Setup:

| Module | Alias | Role |
|--------|-------|------|
| `rig_tail_setup` | `rt_setup` | Orient, mirror and roll the BN skeleton |
| `rig_tail_setup_ui` | `rt_setup_ui` | Tail Setup window |
| `rig_tail_setup_test` | `rt_setup_test` | Tests for the Setup phase |
| `rig_tail_ui_sync_test` | (none) | Tests that the Builder and Setup windows stay in step |
| `rig_tail_layout_test` | (none) | Tests of attribute and roster order across rebuilds |

Joint Chain Build, a removable sub-tool:

| Module | Alias | Role |
|--------|-------|------|
| `rig_tail_chain_spacing` | `rt_chain_spacing` | Spacing math; imports nothing from Maya |
| `rig_tail_chain_build` | `rt_chain` | Maya layer: detect, guard, create, write |
| `rig_tail_chain_build_ui` | `rt_chain_ui` | Joint Chain Builder window |
| `rig_tail_chain_test` | `rt_chain_test` | Tests; the math half runs outside Maya |

Shared:

| Module | Alias | Role |
|--------|-------|------|
| `rig_tail_constants` | `rt_constants` | Constants, settings, caches |
| `rig_tail_naming` | `rt_naming` | Naming templates and name parsing |
| `rig_tail_maya` | `rt_maya` | Scene operations, node creation, binding |
| `rig_tail_joint` | `rt_joint` | Joint chain utilities |
| `rig_tail_math` | `rt_math` | Vector, matrix and B-spline math |
| `rig_tail_matrix` | `rt_matrix` | Matrix offset network builder |
| `rig_tail_mirror` | `rt_mirror` | L/R mirror signs for controls and FX |
| `rig_tail_cache` | `rt_cache` | Joint and control caching, roster order |
| `rig_tail_layout` | `rt_layout` | Channel-box order of the attributes a build makes |
| `rig_tail_restpose` | `rt_rest` | Rest pose the IK curve is built from |
| `rig_tail_meta` | `rt_meta` | Rig manifest: find a built tail and its parts |
| `rig_tail_matchpose` | `rt_matchpose` | Match and switch, on the animator's side |
| `rig_tail_pose` | `rt_pose` | Select, reset, mirror and key controls, on the animator's side |
| `rig_tail_space` | `rt_space` | Space switches: built in the connect phase, switched on the animator's side |
| `rig_tail_picker` | `rt_picker` | Tail Picker window, the animator's UI over the runtime modules |
| `rig_tail_qt` | `rt_qt` | Qt binding: PySide6 or PySide2 |
| `logger_config` | (none) | Shared logging setup |

Every module imports its dependencies as `import rig_tail_x as rt_x`, using
the same alias the `TailReload` button binds.

### Module loading

`install.py` bakes the chosen install's `scripts/` folder into every shelf
button as `TOOL_DIR` and puts it at the front of `sys.path`, so a button runs
the install it was made from even when another copy is registered as a Maya
module. The same path goes into `rigTail.mod` under
`~/Documents/maya/modules/`, which is what makes a bare `import rig_tail`
resolve in the Script Editor.

Every button drops modules from `sys.modules` and imports again. What differs
is how much it drops.

- **`ChainBuild`, `TailSetup`, `TailBuild` and `TailPicker`** drop every
  `rig_tail*` module except `rig_tail_constants`. The purge is whole rather than per-tool
  because each tool sits on the shared core, and dropping only a tool's own
  modules would leave that core at whatever version it was first imported at.
  `rig_tail_constants` is held back because it carries the session's roster
  and settings, so unsaved RIGPARTS edits, the loaded config path and the
  joint and rest caches survive a relaunch.
- **`TailReload`** drops every `rig_tail*` module and `logger_config`, then
  re-imports the lot under the `rt_*` aliases and leaves a commented workflow
  in the Script Editor.

The tests live in `rigTail/test/`, beside `scripts/`, and come only with an
install in place (**Current (this folder)**). Then every button pins
`TEST_DIR` right behind `TOOL_DIR`, binds its tool's test module, and
`rigTail.mod` adds `test` to `PYTHONPATH`. An install to a folder copies no
tests, clears out any an older install left in `scripts/`, and its buttons
import none. `install_worktree.py` always runs in place, so its buttons pin
the worktree's `test/` too.

An edit anywhere in the package is therefore picked up by launching the tool
itself. `rig_tail_constants` is the exception, and `TailReload` is the button
that re-imports it. Nothing patches that module at import time: every module
reads the names it needs directly, so adding or renaming a constant means
clicking `TailReload`.

### Testing

Nine test modules, in `rigTail/test/` with the fixture, the scene harness and
the suite runner. None is needed to run the rig, since they are for changing
it, so an install to a folder leaves them behind (see Module loading). Each
module prints a PASS/FAIL summary and returns a bool. Run them from a
checkout: headless, put `rigTail/scripts` and `rigTail/test` on the path.

| Module | Covers | Needs a scene |
|--------|--------|---------------|
| `rig_tail_chain_test` | Joint Chain Build | math half no, scene half yes |
| `rig_tail_setup_test` | Tail Setup | yes |
| `rig_tail_ui_sync_test` | Builder and Setup windows in step | no |
| `rig_tail_layout_test` | Attribute and roster order across rebuilds | builds its own |
| `rig_tail_build_test` | A built rig | yes |
| `rig_tail_meta_test` | The rig manifest | builds its own |
| `rig_tail_matchpose_test` | Match and switch | builds its own |
| `rig_tail_pose_test` | Select, reset, mirror, key | builds its own |
| `rig_tail_space_test` | Space switching | builds its own |
| `rig_tail_picker_test` | The Tail Picker | builds its own |
| `rig_tail_removal_test` | Removal, and what a build leaves alone | builds its own |

The last six need no skeleton. `rig_tail_test_fixture.build_fixture` opens a
new scene, draws synthetic curved chains and builds them, so the tests run
the same in a GUI session and headless:

```powershell
$env:MAYA_SKIP_USERSETUP_PY = '1'
& "C:\Program Files\Autodesk\Maya2025\bin\mayapy.exe" -c "import sys; sys.path[:0] = ['rigTail/scripts', 'rigTail/test']; import maya.standalone; maya.standalone.initialize(); import rig_tail_meta_test as t; t.run_all()"
```

`run_suite.ps1` runs the headless suite with one Maya version, a log per
test and a summary. Its `compile` step compiles every module with that
version's Python, which catches syntax a newer Python accepts (Maya 2024 is
Python 3.10, 2025 is 3.11):

```powershell
rigTail\test\run_suite.ps1 -Version 2024 -Out $env:TEMP\rig_tail_suite\2024
rigTail\test\run_suite.ps1 -Version 2027 -Tests compile,picker -Out $env:TEMP\rig_tail_suite\2027
```

`rig_tail_test_harness` is for a test written against a real scene rather
than a fixture. `open_scene` renames the scene to a scratch path as it opens
it, so a stray save cannot overwrite the original:

```python
import sys
sys.path.insert(0, r'<repo>/rigTail/test')
import rig_tail_test_harness as mh
mh.start()                        # mh.start(qt=True) for the picker or the windows
mh.open_scene(r'C:/.../squid_rig.0017.ma')
import rig_tail_meta as rt_meta
c = mh.Checks('SCENE')
c.check('twelve tails', len(rt_meta.find_rigs()) == 12)
mh.finish(c)                      # prints the summary, exits 0 or 1
```

In a GUI session both refuse to replace a scene with unsaved changes unless
called with `force=True`. Constants are restored after every build.

**`rig_tail_matchpose_test` is a specification.** It was written before the
matcher, and reports NOT IMPLEMENTED for every case if `rig_tail_matchpose`
is missing. It holds the exact directions (every pair within SplineIK, IK and Float, and
Float into Indiv FK, unstretched, stretched and squashed) to 1e-3 units,
0.01° and 1e-4 scale, there and back, at global scale 1 and 2. Two checks run without the
matcher: every pose moves the joints by whole units on a raw switch, so a
missing matcher cannot pass by accident, and a raw switch of an unposed rig
does not pop. The module docstring explains why each direction is or is not
exact. FK into each IK-family mode is a fit, held to a budget per kind of
pose (`FIT_BUDGET`, about 1.5 times what the fixture measures) on smooth,
kinked and stretched FK poses, and from rest it must not pop. Into FK on a
rig without Indiv FK is held to `VAR_FK_BUDGET` on its own fixture, with and
without `fit_layout`, on unstretched and stretched Float poses and on poses
whose falloffs are too narrow to bend every joint, and the FK chain must end
the pose's length. Once the matcher exists, the
suite also checks how it behaves in a shot: one undo restores everything (an
FK fit included), an animated shot gets keys where the matcher wrote, a
direction it cannot solve changes nothing, a tail inheriting from the cog
switches alone, and a stretch dial shared by two tails is set only when both
want it, the tail needing its own length being switched to Base otherwise
(`test_shared_length`, which first checks with
`rig_tail_build_test.test_indiv_fk_gain` that the pair's mirrored Indiv FK
controls turn their joints fully).

**`rig_tail_pose_test` holds a mirror to the joints.** After mirroring an
L/R pair, the target tail's BN joints must stand at the source's reflected
through the cog's YZ plane, positions to 1e-3 units and each joint axis to
0.01° either way round, in every mode, with the cog moved and turned, both
ways across, and for a flip. Each pose leaves the target tail units away
from the mirror image first, so a mirror that does nothing cannot pass. The
other checks cover what a target names, reset to defaults and to the rest
pose, keys in an animated shot, one undo per call, and a referenced pair
under a namespace.

**`rig_tail_space_test` is a specification.** It holds the switch to 1e-3
units and 0.01°: switching any space control from any space to any other,
with the root, cog and base moved and the tail posed, keeps the control and
every BN joint where they stand (a Float control, which cannot turn, by
position). A raw switch at rest moves nothing, and a control in a space
follows exactly what that space follows. It also covers one undo per switch,
keys in an animated shot, `SPACES_EXTRA` reaching the controls on a light
rebuild, offsets and the chosen space surviving one, pose matching with the
top control or the last IK control in World, and a referenced rig.

**`rig_tail_picker_test` needs its own entry point headless.** Maya
standalone starts a Qt application that cannot hold widgets, so `main()`
makes an offscreen one first and only then starts Maya; `main(png)` also
renders the window to a PNG. In a GUI session `run_all()` works as the
others do. `rig_tail_ui_sync_test` opens windows too, so it has the same
`main()`.

```powershell
& "C:\Program Files\Autodesk\Maya2025\bin\mayapy.exe" -c "import sys; sys.path[:0] = ['rigTail/scripts', 'rigTail/test']; import rig_tail_picker_test as t; t.main()"
```

```python
import rig_tail_chain_test as rt_chain_test
rt_chain_test.run_math()      # safe, and runs outside Maya
rt_chain_test.run_scene()     # MUTATING: reload the scene afterwards

import rig_tail_setup_test as rt_setup_test
rt_setup_test.run_all()

import rig_tail_build_test as rt_build_test
rt_build_test.run_all()
```

`run_math()` is the only entry point that needs no Maya, since the spacing
layer imports nothing from it:

```bash
python -c "import sys; sys.path[:0] = ['rigTail/scripts', 'rigTail/test']; import rig_tail_chain_test as t; t.run_math()"
```

run from the repo root. It pins the properties the tool's promises rest
on: endpoints land on 0 and 1 for every mode, invert is its own inverse,
Power and Ratio taper base to tip, both interpolants reproduce their knots,
re-applying a profile to its own result does not drift, and a clean count
change snaps to every other original exactly.

**Mutating tests restore what they can, not everything.** The scene tests
snapshot names, positions and radii and put them back between tests, but a
shrink deletes joints and they return as new nodes. Reload the scene after a
scene run. `test_guards` is the exception, since it works on its own scratch
chain and never touches the loaded skeleton.

**`test_containment` is an architecture test.** It reads every core module
in `rigTail/scripts/` and fails if any imports `rig_tail_chain*`, which is what keeps Joint Chain
Build removable. Comments and docstrings may name the sub-tool, and only an
import couples the core to it.

### Module reference

#### rig_tail.py (rt)

Entry points and build orchestration.

| Function | Purpose |
|----------|---------|
| `build_rig_tail(fk, ik)` | Run the full pipeline over the active rig parts |
| `rig_tail_single(root, fk=True, ik=True, start_jnt=None, end_jnt=None)` | Build one tail from one chain |
| `rig_tail_multiple(root, fk=True, ik=True)` | Build every part in `RIGPARTS` |
| `rig_tail_selected(root, fk=True, ik=True)` | Build the parts of the selected joints |
| `rig_tail_fk(rigname, typ='fk')` | FK system for one part |
| `rig_tail_ik(rigname, typ='ik')` | IK system for one part |
| `restore_bn_for_build(parts)` | Put BN back on its rest pose before building |
| `guard_unique_rigparts()` | Refuse to build while two chains share a rig part name |
| `setup_tails(root=None, dry_run=None)` | Delegate to the Setup phase |
| `main()` / `main_setup()` | Launch the Builder or Setup window |

#### rig_tail_constants.py (rt_constants)

Every setting, the session's roster and the caches, plus the JSON config
round-trip. Listed in full under
[Settings](#settings).

| Function | Purpose |
|----------|---------|
| `save_config(path=None)` / `load_config(path=None)` | Write and read a JSON config |
| `get_user_editable_config()` | The dict that round-trips through a config |
| `active_rigparts()` | `RIGPARTS` minus `RIGPARTS_EXCLUDE` |
| `effects_enabled()` | Whether any FX option is on |
| `ikfk_mode_index(name)` | Index of a mode in `IKFK_MODES`, or None |
| `ikfk_fk_mode_index()` / `ikfk_default_index()` | The FK slot, and the startup mode |
| `update_ikfk_modes(modes)` | Replace the mode list and rebuild what derives from it |
| `rebuild_derived()` | Regenerate values derived from other constants |

#### rig_tail_cleanup.py (rt_cleanup)

Teardown of a previous rig, plus the group structure a build needs.

| Function | Purpose |
|----------|---------|
| `cleanup_rig(fk, ik)` / `cleanup_rigname(rigname, fk, ik)` | Tear down all parts, or one |
| `cleanup_connections(rigname, fk, ik)` | Light path: break connections, keep nodes |
| `remove_shared_nodes(parts)` | Delete the shared nodes an older build left, and send those parts down the full path |
| `cleanup_anim_effects(rigname)` | Remove the FX network for a part |
| `standing_sdk_curves(anim_curves)` | SDK curves the sweep must spare |
| `cleanup_dangling_curveinfo()` / `cleanup_dangling_unit_conversions()` | Drop orphaned utility nodes |
| `remove_rig(parts=None)` / `removal_scope(parts=None)` | Remove the rig, keeping the BN skeleton; what that takes and leaves |
| `capture_bn_poses(parts, rest=True)` | Stored rest first, live positions as fallback |
| `restore_bn_skeleton(parts, poses=None, bn_paths=None)` | Put BN back on a captured pose |
| `restore_fk_joint_chain(rigname)` | Rebuild the FK chain under its SDK groups |
| `fk_sdk_structure_is_current(rigname)` | Whether the SDK stack matches the settings |
| `setup_rig(fk, ik)` | Create the group structure a build needs |
| `set_root(root)` / `find_existing_root_grp()` | Resolve the rig root |
| `set_joints(rigname, start_jnt=None, end_jnt=None)` / `set_joints_auto()` | Populate the joint caches |
| `detect_joints_bn()` / `bn_start_candidates()` | Find BN chains in the scene |
| `duplicate_rigparts()` | Rig part names claimed by more than one chain |
| `fk_ik_match_bn(rigname, tol=None)` | Whether the rig chains still match BN |
| `rigpart_has_joints(rigname)` | Whether a part has a chain in the scene |
| `rename_rigpart(old, new)` / `rename_components(...)` | Rename a part in place, by whole name token |
| `rig_leftovers(parts=None)` | Nodes a teardown would remove |
| `resolve_node_types(types)` | Map build-time node type names onto the running Maya's |

#### rig_tail_control.py (rt_control)

Control curves: the root/cog/base hierarchy, the variable-FK set, and the IK
sets, plus colors, shapes and channel-box attributes.

| Function | Purpose |
|----------|---------|
| `create_root_cog()` / `create_basectrl(rigname)` | The shared top of the hierarchy |
| `create_controls_fk(rigname, ...)` | The sliding variable-FK set |
| `create_controls_ik(rigname, ...)` | The chained IK set |
| `create_spline_controls_ik/_float/_spline(...)` | The Float and SplineIK sets |
| `create_spline_up_vectors(rigname, ...)` | The bracketing up-vector pair |
| `spline_control_index(i, n)` | Map a cluster onto its SplineIK control |
| `get_controls_ik(rigname)` / `get_control_hierarchy(...)` | Find an existing control set |
| `get_control_position(ctrl)` | A control's position along the chain |
| `create_control(...)` / `create_control_match_list(...)` | Build one control, or a row |
| `build_control_shapes(...)` / `create_control_shape(...)` | Shape creation and replacement |
| `create_circle_control` / `create_sphere_control` / `create_cube_control` | The shape primitives |
| `set_control_color(ctrl, color)` | Write the override color onto the shapes |
| `orient_control_aims(...)` / `orient_aim_controls_nulls(...)` | The shared IK row frame |
| `mirror_control_frames(rigname, ...)` | Apply the mirror signs to a control row |
| `add_fk_attributes_to_controls(...)` | Position and Falloff on the FK controls |
| `set_attributes_visibility_fk/_ik(...)` | Channel-box visibility per mode |

#### rig_tail_curve.py (rt_curve)

Curves, spline IK handles and clusters, including the driver and solver
curve pair.

| Function | Purpose |
|----------|---------|
| `create_curve(rigname, positions, typ)` | Create or reuse a curve through positions |
| `driver_curve_positions(rigname, joints)` | CV positions for the low-resolution driver |
| `solver_curve_cvs(joints, ...)` | CVs that place joints correctly by arclength |
| `connect_driver_to_solver_curve(rigname, ...)` | Wire the offset-from-rest relationship |
| `rest_aim_frames(rigname, joints)` | Per-CV rest frames the offset is held in |
| `wire_aim_frame(...)` / `base_up_node(rigname)` | The frame nodes the offset multiplies through |
| `create_spline_handle(rigname, ...)` / `get_spline_handle(rigname)` | The ikSpline handle |
| `rename_spline_handle(rigname, handle)` | Conform a handle's name on rebuild |
| `create_cluster(...)` / `create_clusters_on_curve(...)` | Clusters on the driver curve |

#### rig_tail_fk.py (rt_fk)

Variable FK: N sliding controls whose rotation is distributed to the joints
by position and falloff.

| Function | Purpose |
|----------|---------|
| `control_position_plug(rigname, ctrl)` | The shared `joint_pos` output for a control |
| `set_curveinfo_fk(rigname, ctrl, ...)` | Draw a control on the FK curve |
| `falloff_rotation(rigname, ...)` | The four-node weighting network per joint |
| `create_sdk_groups(rigname, ...)` / `get_sdk_groups(rigname, ...)` | The per-joint SDK stack |
| `put_jnt_under_sdk_groups(rigname, ...)` | Parent each FK joint under its stack |
| `connect_twist_roll(rigname, ...)` | FK-side twist, roll and offset |
| `connect_root_turn(rigname, ctrl, joint)` | Turn FK's root joint with the up-vector base control |
| `offset_unit_scale(rigname)` | Convert offset units between FK and IK |

#### rig_tail_stretch.py (rt_stretch)

Squash and stretch: one ratio driving joint spread and joint scale, plus the
IK control spread.

| Function | Purpose |
|----------|---------|
| `build_stretch(rigname, ...)` | Create the ratio and scale nodes |
| `connect_stretch_to_joints(rigname, ...)` | Wire the basectrl sliders to the joints |
| `connect_fk_stretch_to_joints(...)` / `connect_ik_stretch_to_joints(...)` | The per-mode routes |
| `connect_stretch_to_ik_controls(rigname, ...)` | Spread the IK controls from the dial |
| `spread_nested(...)` / `spread_flat(...)` | The two spread rules, chosen by a group's parent |
| `spread_factor_node(rigname)` / `spread_rest(...)` | The shared factor and its baked rest |
| `ik_control_groups` / `float_control_groups` / `spline_control_groups` | The groups each rule covers |
| `create_stretch(...)` / `create_squash(...)` | The ratio and its inverse-square scale |
| `connect_preserve_volume(...)` / `connect_joint_squash(...)` | Volume preservation and trim |
| `create_world_scale(...)` / `connect_world_scale(...)` | Thickness at global scale, and the constraint that measures it |
| `global_scale_plug(rigname)` / `stretch_length(rigname, typ)` | Global scale as one plug, and ratio × global scale for bone length |
| `add_stretch_attributes_to_basectrl(...)` | The stretch dials |
| `add_jntscale_attributes_to_basectrl(...)` | The thickness dials |
| `set_curveinfo_stretch(...)` / `fallback_curve_length(...)` | Live and rest curve length |
| `build_advanced_twist(rigname, ...)` | Advanced twist on the spline handle |

#### rig_tail_connect.py (rt_connect)

The final wiring phase: parenting, switch and channel-box attributes, and the
IKFK mode SDKs.

| Function | Purpose |
|----------|---------|
| `connect_rig_tail(rigname, fk, ik)` | Run the whole connect phase for a part |
| `connect_root()` / `connect_cog()` / `connect_basectrl(rigname)` | Parent the shared hierarchy |
| `connect_fk(rigname)` / `connect_spline_fk(rigname)` | Parent and wire the FK system |
| `connect_ik(rigname)` / `connect_spline_ik(rigname)` | Parent and wire the IK systems |
| `connect_twist_roll_ik(rigname)` | Twist, roll and offset on the spline handle |
| `connect_stretch(rigname)` / `connect_effects(rigname)` | Hand off to stretch and FX |
| `add_attributes_ikfk_switch(rigname, ...)` | The per-tail IKFK switch on the cog |
| `add_ikfk_attributes_to_basectrl(...)` / `add_twist_attributes_to_basectrl(...)` | Basectrl dials |
| `add_switch_proxies_to_control(...)` / `add_proxy_attributes_to_controls(...)` | Proxy the dials onto every control |
| `setup_switch_fk/_ik/_upvec(...)` | Mode SDKs fading weights and visibility |
| `constrain_spline_controls(rigname)` | Constrain the SplineIK set to the clusters |
| `weight_mid_to_its_place(rigname)` | Weight `mid` between `bot` and `top` |
| `match_fk_to_ik_rest(rigname)` | Align the FK chain to the IK rest |
| `enforce_attr_order(...)` / `rootctrl_attr_specs()` | Hold the root control's channel-box order stable |
| `cache_controls_ik` / `get_cached_controls_ik` / `clear_control_cache` | Per-build control cache |

#### rig_tail_anim.py (rt_anim)

Curl, wave, noise and loop FX, written into per-effect matrices.

| Function | Purpose |
|----------|---------|
| `build_anim_effects(rigname, ...)` | Build every enabled effect for a part |
| `build_curl(rigname, ...)` | Static bend with a shared falloff profile |
| `build_wave(rigname, ...)` | Traveling sine along the chain |
| `build_noise(rigname, ...)` | Per-joint jitter |
| `build_loop(rigname, ...)` | Modulo time for seamless cycling |
| `add_anim_attributes_to_basectrl(rigname, ...)` | The FX dials |
| `sync_expressions(rigname, ...)` | Rewrite only the expressions that differ |
| `remove_expressions(rigname)` | Drop a part's FX expressions |

#### rig_tail_maya.py (rt_maya)

Maya scene operations, node creation and geometry binding, grouped by area.

| Area | Functions |
|------|-----------|
| Existence | `obj_exists`, `remove`, `existing`, `unique_path`, `leaf`, `is_end_joint` |
| Parenting | `parent_to`, `is_parent`, `get_constraint` |
| Scene queries | `get_geometry_from_scene`, `get_joints_from_scene`, `get_controls_from_scene`, `is_control`, `is_geometry`, `list_hierarchy` |
| Connections | `disconnect_all`, `disconnect_nodes`, `ensure_connect`, `break_connection`, `remove_nodes`, `curveinfo_consumers`, `plug_and_children` |
| Transforms | `opm`, `reset_opm`, `reset_transforms`, `match_transform` |
| Channels | `set_channel_flags`, `has_non_default_locked_attributes`, `set_joint_channels`, `finalize_joint_channels` |
| Visibility | `set_visibility`, `set_transform_visibility`, `set_curve_visibility`, `set_group_visibility` |
| Color | `set_joint_color`, `color_skeletons` |
| Node creation | `create_node`, `current_node_type`, `shared_node_names`, `create_group`, `create_condition`, `create_condition_multi`, `create_curveinfo`, `get_num_cv`, `sdk`, `swap_shapes` |
| Attributes | `add_attribute_enum`, `set_attr_value`, `remove_attribute`, `attribute_is_reusable`, `attribute_is_proxy` |
| Binding | `bind_geometry`, `unbind_geometry`, `unbind_geometry_all`, `geometry_transforms`, `find_geometry_for_rigname`, `geometry_matches_rigname`, `report_missing_geometry` |
| Skin preservation | `bind_enabled`, `keep_weights`, `joints_missing_from_skin`, `find_skincluster`, `skin_influence_indices`, `add_missing_influences`, `rebaseline_skin`, `bind_skincluster`, `unbind_skincluster` |
| Session | `force_refresh`, `ensure_plugins`, `build_performance_scope`, `build_timer`, `timed` |

#### rig_tail_naming.py (rt_naming)

Naming templates and name parsing.

| Function | Purpose |
|----------|---------|
| `fstr(rigname, template, TYPE='', NN='', nn='', TAG='')` | Evaluate a naming template |
| `get_rigname(node, template)` | Extract a rig name from a node name |
| `part_owner(rignames)` | Lookup from a node name to the part it belongs to |
| `compile_template_to_regex(template)` / `parse_placeholder(token)` | Template to matcher |
| `get_index_from_name(name)` / `replace_index_in_name(name, index)` | Read and rewrite the index token |
| `strip_group_suffix(name)` / `titlecase(name)` | Name helpers |
| `find_mirror_pairs(rigparts)` / `mirror_partner(rigname)` | Pair rig parts by side prefix |
| `name_matches_rigname(...)` / `name_contains_rigname_terms(...)` | Whole-token matching |
| `rename_shapes(node, name)` | Rename shapes to match their transform |

`fstr` evaluates the template against locals holding the component tokens, so
a template may reference `GRP`, `CTRL`, `JNT`, `SDK`, `CRV`, `CSR`, `HDL`,
`EFF`, `VIS`, `COND` and `CST`.

#### rig_tail_mirror.py (rt_mirror)

Measures how an L/R pair's chains actually relate, and reports the signs that
make their dials agree.

| Function | Purpose |
|----------|---------|
| `rotation_signs(rigname)` | Per-axis sign for rotation dials |
| `translation_signs(rigname)` | Per-axis sign for translation dials |
| `control_signs(rigname)` | Signs for mirroring a control row |
| `mirrored_matrix(matrix, signs)` | Apply those signs to a matrix |
| `spline_up_vector()` / `aim_axis()` | The stated up direction and the aim axis |
| `flip_control_aim(rigname)` | Whether a side's control row aims backwards |
| `behavior()` | The active `MIRROR_BEHAVIOR` |
| `aim_reversed(rigname)` | Log when the skeleton and the setting disagree |

#### rig_tail_cache.py (rt_cache)

The joint and control caches that make a rebuild incremental.

| Function | Purpose |
|----------|---------|
| `active_parts()` | Included parts, in `RIGPARTS` order |
| `excluded_parts()` / `include_parts(parts)` | Read and edit the exclusion |
| `scene_order()` | Rig parts in the order the cog's switches list them |
| `place_index(roster, name, anchor=None)` / `add_part(name, anchor=None)` / `order_parts(names)` | Add parts to the roster without moving the parts in it |
| `is_built(name)` / `built_parts()` | Whether the scene holds a built rig for a part; every part it holds one for |
| `standing_parts()` | Parts a build leaves alone: excluded, or built and no longer listed |
| `validate_cache()` | Whether the cached joints still describe the scene |
| `validate_cache_structure()` / `validate_cache_joints()` | The two halves of that check |
| `cache_controls_ik(...)` / `get_cached_controls_ik(...)` / `clear_control_cache()` | Per-build control cache |

#### rig_tail_layout.py (rt_layout)

Channel-box order for the attributes a build makes. Every attribute the
build makes or reuses is declared, in order, while the build records; that
is the order a build from scratch gives. At the end of the build, each
declared node that lists them in another order is laid down again from the
first attribute out of place, values, keys and connections kept. A master
laid down takes every proxy of it along, from that proxy on; a proxy on a
node the build did not touch (an excluded part's) holds the master's node as
it is.

| Function | Purpose |
|----------|---------|
| `recording()` | Context for one build (the three `rig_tail_*` entry points) |
| `declare(node, attr)` | Note an attribute the build wants; `rt_maya.add_attribute_enum` and `rt_maya.ensure_attr` call it |
| `sweep(skip=())` / `build_dial(attr)` | Delete the build's dials it did not declare this time (an option turned off), keys and all |
| `relay()` | Lay down again each declared node that lists out of order |
| `is_proxy(plug)` | Whether a dynamic attribute is a proxy |
#### rig_tail_restpose.py (rt_rest)

The rest anchor: the canonical pose the IK curve is built from.

| Function | Purpose |
|----------|---------|
| `capture_rest_pose(rignames=None)` | Store the current BN pose as the anchor |
| `curve_source_positions(rigname, joints)` | Positions the IK curve is built from |
| `rest_positions(rigname, joints)` | The stored rest, or live as fallback |
| `clear_rest_pose(rignames=None)` | Drop the stored pose for the named parts |

The build touches this module in two places: `build_rig_tail` calls
`capture_rest_pose` once at build start, and `rig_tail_ik` calls
`curve_source_positions` to decide what the IK curve is built from.
`curve_source_positions` always falls back to live positions.

#### rig_tail_meta.py (rt_meta)

The rig manifest. An animator's shot references the rig under a namespace
and never ran a build, so `rig_tail_constants` says nothing about the rig in
front of them. The build therefore leaves one `network` node per rig part,
`{rigname}_rigTail_meta`, that records the rig's nodes by message connection
and its facts (modes, switch attributes, control counts, side and mirror
partner) as plain attributes. Message connections survive namespaces,
references and renames, where stored names would not.

| Function | Purpose |
|----------|---------|
| `write_manifest(rigname, fk, ik)` | Create or refresh one part's manifest; `connect_rig_tail` calls it last |
| `remove_manifest(rigname)` / `rename_manifest(old, new)` | Follow a teardown or a rig part rename |
| `find_rigs(namespace=None)` | Every manifest in the scene, or in one namespace (`''` for the root) |
| `find_rig(rigname, namespace=None)` | One part; raises when the name is ambiguous across namespaces |
| `rig_from_node(node)` | The part a control or joint belongs to |
| `rig_scale(rig)` | The uniform scale the rig is under, read off its base control |
| `RigPart` | Typed access: node lists base to tip, `space_ctrls`, `rest_fit`, `mode_controls(mode)`, `mode_index(mode)`, `mode_plug()`, `mode()`, `set_mode(mode)`, `inherit_plug()`, `inherits()`, `inherited_dials()`, `set_inherit(cog)` |
| `copy_channel(src, dst)` / `clear_channel(plug)` | Make one channel hold what another does at every frame (its keys copied); take a channel's driver off |

#### rig_tail_test_fixture.py (rt_fixture)

| Function | Purpose |
|----------|---------|
| `build_fixture(parts=('C_tail',), joints=12, ...)` | New scene, synthetic chains, a build; returns `{part: RigPart}` |
| `isolated_constants()` | Context manager that restores every constant a build changes |
| `guard_unsaved(force=False)` | Refuse to replace a GUI scene with unsaved changes |
| `reset_pose(rig)` | Every free keyable channel back to its default |
| `bn_matrices(rig)` / `compare_matrices(a, b)` | Joint world matrices, and their worst position, rotation and scale error |
| `evaluate()` | Force the graph to evaluate |

#### rig_tail_joint.py (rt_joint)

Joint chain utilities.

| Function | Purpose |
|----------|---------|
| `get_joint_chain(start_jnt, end_jnt=None)` | Walk a chain, stopping where the rig part changes |
| `get_joint_hierarchy(root)` | Every joint under a root |
| `get_joint_position_from_list(joints)` | World positions for a joint list |
| `set_joint_attributes(joints)` | Apply the standard joint channel settings |
| `is_equal_joint(jnt1, jnt2)` | Compare two joints by position and orientation |

#### rig_tail_math.py (rt_math)

Vector, matrix and B-spline math. No Maya dependency beyond node queries.

| Area | Functions |
|------|-----------|
| Sequences | `linspace`, `cumulative_lengths`, `length_fractions`, `nearest_index` |
| B-spline | `clamp_degree`, `clamped_uniform_knots`, `greville_fractions`, `bspline_point`, `bspline_arclength_table`, `bspline_at_arclength` |
| Vectors | `transform_vector`, `invert_matrix`, `get_vec_length`, `axis_vector_colinearity` |
| Positions | `get_world_pos`, `get_local_pos`, `get_local_vec`, `get_local_vec_to_worldspace` |
| Orientation | `get_axis_orientation`, `get_local_orientation` |

#### rig_tail_matrix.py (rt_matrix)

The matrix network that drives every BN joint.

| Function | Purpose |
|----------|---------|
| `build_matrix_offset_network(rigname, fk, ik)` | Build the network for a whole rig part |
| `create_matrix_nodes_for_joint(rigname, jnt, ...)` | The per-joint blend, mult and compose nodes |

The network blends the FK and IK drivers with a `blendMatrix`, multiplies in
the FX matrices from `rig_tail_anim` and the `squashInv` term from
`rig_tail_stretch`, and writes the result to `offsetParentMatrix`.

#### rig_tail_qt.py (rt_qt)

The Qt binding for the tool windows, resolved once for the running Maya.

| Maya | Qt | Binding | Python |
|------|-----|---------|--------|
| 2024 | 5.15.2 | PySide2 / shiboken2 | 3.10.8 |
| 2025 | 6.5.3 | PySide6 / shiboken6 | 3.11.4 |
| 2026 | 6.5.3 | PySide6 / shiboken6 | 3.11.4 |
| 2027 | 6.8.3 | PySide6 / shiboken6 | 3.13.9 |

| Name | Purpose |
|------|---------|
| `QtWidgets`, `QtCore`, `QtGui` | The resolved binding's modules |
| `wrapInstance` | shiboken's pointer wrapper, for parenting to Maya |
| `QT_BINDING` | `'PySide6'` or `'PySide2'`, for logging and errors |

#### logger_config.py

Shared logging setup for every module.

| Function | Purpose |
|----------|---------|
| `logger_setup(name)` | The module logger each file binds at import |
| `set_level(level)` / `reset_levels()` | Raise or restore verbosity for a session |
| `abort_build(message)` | Raise `RigTailBuildError` to stop a build cleanly |

#### Test modules

All in `rigTail/test/`.

| Module | Entry points |
|--------|--------------|
| `rig_tail_chain_test` | `run_math()`, `run_scene(chain='C_tail')`, `run_all()` |
| `rig_tail_setup_test` | `run_math()`, `run_scene(base='fintail', chain='C_tail')`, `check_mirror(base='fintail')`, `check_skin(rigname='C_tail')`, `run_all()` |
| `rig_tail_ui_sync_test` | `main()` (headless), `run_all()`, `test_load_reaches_other()`, `test_save_collects_both()`, `test_rigparts_refresh()`, `test_rigparts_editor()`, `test_ik_only_load()`, `test_relaunch()`, `test_hidden_relaunch()` |
| `rig_tail_build_test` | `run_all(rigname='tail')`, `report_bend(rigparts)`, `probe(stage, rigname)`, `measure_rebuild_degradation(rigparts, rebuilds=2)`, `test_build_exclusion(rigname)`, `test_remove_rig(tolerance=0.001)`, `profile_build(...)`, `profile_cmds()` |
| `rig_tail_meta_test` | `run_all(force=False)`, `test_manifest_contents()`, `test_rebuild_refresh()`, `test_remove_rig()`, `test_dashboard_routing()`, `test_referenced_namespaces()`, `test_reference_isolation()`, `test_reader_containment()` |
| `rig_tail_matchpose_test` | `run_all(force=False, global_scales=(1.0, 2.0))`, `test_rest_agreement(rig)`, `test_pose_sensitivity(rig)`, `test_exact_directions(rig)`, `check_direction(rig, src, dst, seed, matcher)`, `test_fit_directions(rig)`, `pose_fk(rig, seed, smooth=True)`, `test_undo(rig)`, `test_keys(rig)`, `test_refused(rig)`, `test_fk_length(rig)`, `test_shared_switch()`, `test_shared_length()`, `test_variable_fk(seeds)`, `test_long_tail(joints)` |
| `rig_tail_pose_test` | `run_all(force=False)`, `test_controls()`, `test_select()`, `test_reset()`, `test_reset_keys()`, `test_key()`, `test_mirror()`, `test_flip()`, `test_mirror_mode()`, `test_mirror_refused()`, `test_mirror_undo()`, `test_referenced()`, `test_reader_containment()` |
| `rig_tail_space_test` | `run_all(force=False)`, `test_spaces_built()`, `test_rest()`, `test_follow()`, `test_switch_holds()`, `test_undo_and_keys()`, `test_targets()`, `test_extra_space()`, `test_rebuild_keeps()`, `test_matchpose_in_space()`, `test_referenced()`, `test_reader_containment()` |
| `rig_tail_picker_test` | `main(png=None)` (headless), `run_all(force=False)`, `snapshot(path)`, `test_tails()`, `test_pick()`, `test_modes()`, `test_pose()`, `test_spaces()`, `test_jobs()`, `test_relaunch()`, `test_containment()` |
| `rig_tail_layout_test` | `run_all(force=False)`, `test_option_toggles()`, `test_roster_order()`, `test_roster_helpers()` |
| `rig_tail_removal_test` | `run_all(force=False)`, `test_build_leaves_standing()`, `test_remove_part()`, `test_remove_rig_scope()`, `test_no_leftovers()`, `test_fresh_session()`, `test_overlapping_names()`, `test_rescue()`, `test_other_rigging()` |
| `rig_tail_test_harness` | `start(qt=False)`, `open_scene(path)`, `Checks(title)`, `positions(nodes)`, `moved(nodes, before)`, `evaluate()`, `finish(*checks)`; headless only |

`rig_tail_build_test` also carries per-system checks (`test_matrix`,
`test_ikfk_drive`, `test_inherit_routing`, `test_cog_layout`, `test_stretch`,
`test_global_scale`, `test_indiv_fk_gain`, `test_wave`, `test_curl`, `test_solver_curve_shape`,
and others) plus scene inspection
helpers (`show_data_flow`, `print_chain`, `dump_chain`, `print_matrix`).

## Design notes

### Design principles

Five decisions shape everything below.

**Pure matrix drive.** BN joints are driven entirely through
`offsetParentMatrix`: a `blendMatrix` between the FK and IK drivers, fed
through `multMatrix` and `composeMatrix` by `rig_tail_matrix`. There are no
constraints and no Euler decomposition, and joint translate, rotate and scale
stay zeroed. Because FK and IK are blended as matrices, mode switching needs
no separate switching network.

**Rebuild-safe by name.** Every node is looked up by its templated name and
reused rather than recreated. `rig_tail_cache` compares the current joints
against the cached ones and decides, per rig part, whether a rebuild needs a
full teardown or only re-wiring. Painted weights and hand-edited control
shapes survive.

**A stored rest anchor.** The IK curve is built from a rest pose held by
`rig_tail_restpose` rather than from live joint positions, so repeated
rebuilds reproduce the same rig instead of compounding curve smoothing.

**Stock nodes only.** The whole system is built from nodes that ship with
Maya and wired with `maya.cmds`. The module installs by copying scripts, a
scene opens anywhere Maya does, and every intermediate value stays an
inspectable plug that can be debugged in the Node Editor. The cost is node
count, which scales with controls times joints, so the weighting network is
kept deliberately lean.

**One-way containment.** Joint Chain Build imports from the core, and no core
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

The SplineIK set is fixed at five controls on fixed tail fractions whatever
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

Global scale travels the same two channels. The skeleton groups sit outside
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

### Chain spacing and writing

**Spacing.** Shape is a centripetal Catmull-Rom curve through the chain's own
positions, and distribution is where along that arclength each joint sits.
The profiles are analytic functions of `j/(n-1)`, which makes them
count-independent and idempotent. Catmull-Rom and PCHIP both reproduce their
knots, so re-spacing at an unchanged count returns the chain untouched, and
re-applying a profile to its own result is a no-op. Shrinking is the one
lossy operation, because curvature between retained joints is unrecoverable
by any algorithm.

Both parametric profiles taper the same way. Power and Ratio start with long
segments at the base and shorten toward the tip, so a larger number is a
stronger taper in either mode, and Invert is the single control that swaps
direction. Power evaluates `t**(1/k)` to get there.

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

Out of FK is a fit because ten freely bent joints cannot all lie on a curve
shaped by five points. The unknowns are the target controls' world positions
and a tilt for each up-vector control, 19 in all. The spline handle reads its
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
that three falloffs cannot share out, and its joints to within 3.3% of the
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
