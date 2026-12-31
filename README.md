# Stellar Scene Forge

A Blender 3.6 add-on for authoring Starfield animations for **OSF Animation**. Import a race rig, animate it, and export a glTF clip that OSF plays as-is.

**Formerly "SAF Toolkit".** SAF is no longer used; the add-on now targets OSF Animation (1.4.0). See *Upgrading from SAF Toolkit* below.

**Contributing:** base models for more races are welcome as Pull Requests. If you can build base models in NifSkope, add them under `templates/`.

---

## Features

* **Bring In a Model:** spawn base race models and skeletons from the bundled templates (race, variant, model). Rigs display as octahedral bones in front of the mesh.
* **VCO bodies:** pose and animate on the VCO (Vitruvian Character Overhaul) female, male or erect male body with the game's head attached, read from **your own VCO install and game files** (see *VCO bodies* below).
* **OSF Clip Export:** one click exports the selected actor's animation as an embedded `.gltf` clip ready for OSF Animation:
  * Blender's `.001` name suffixes are stripped from the actor's bones, objects and actions for the export only, and the top node is named `Root`. Your scene is put back as it was afterwards (names, mode and selection), so several actors can share one `.blend`.
  * The export root carries no rotation (OSF keeps a root's rotation, which would tip the actor over).
  * The body animation is the first animation in the file (OSF plays only the first one). If the actor has other actions, the export message says so.
  * Only the actor's own action is written; other actors' actions that Blender would add are left out.
  * Physics bones (`TF_*`, driven in game by TFPhysics) and face bones (`faceBone_*`, the game's expressions) get no channels unless you keyed them, so the clip does not pin them at rest.
  * Animation data only: meshes, materials, skins and morphs are left out.
  * Every written clip is checked last (no rotation or scale on the export root, body animation first). A clip that fails is named in the error and the export stops. Leftover temp copies from older exports (`SAF_TMP_*`) are dropped.

A pack is built with **New Pack** and zipped for a mod manager with **Zip Pack** (SF Scene tab).

---

## Installation

1. Download the latest release (`stellar_scene_forge.zip`).
2. Open Blender 3.6.
3. **Edit > Preferences > Add-ons > Install...**, pick the zip.
4. Tick **Animation: Stellar Scene Forge**.
5. The panels are in the 3D Viewport sidebar (press `N`), on four tabs (see **Where things are** below).
6. On **SF Model**, open **Setup** and click **Check Setup** (2.5.78). It says whether Blender's version, Geometry Bridge, VCO, the game, SFSE, OSF Animation and SIF were found, what each is for, and what to do when one is missing. **Folders in Preferences...** is where the VCO and game folders are set by hand.

### Your own pack, from nothing (2.5.78)
1. **SF Scene > Open Scene Builder > New Pack**: type a name, pick the folder to keep it in (blank: Documents) and click **Make Pack**. It makes `<Name>/OSF/<Name>/<name>.osf.json` and a `clips` folder beside it, and sets the Pack File and the Export Path to them. It never writes over a pack, and refuses the game and mod manager folders.
2. Animate, export the clips, build the scene and click **Write Scene to Pack**.
3. **Zip Pack** checks every clip your scenes play and writes `<Name>.zip` beside the `OSF` folder, ready for a mod manager. Backups and `.blend` files stay out. A missing or broken clip stops it, and the message names the clip. It zips the `OSF` folder only; plugins or scripts beside it are named, not packed.

A new user's walk through all of it: [Your first scene](docs/guide/02-your-first-scene.md).

### Where things are
The sidebar has one tab per job, in this order:
- **SF Model**: everything about a model, top to bottom:
  - **Bring In a Model** (Race, Variant, Model, **Import Model**, **Switch Rig to VCO...**) and **Bring In a Prop**;
  - **Model to Work On** (the first box): the Target and its size (the size buttons, or **Set Size**);
  - **Always in view (2.5.68):** the Target is also in the bar across the top of the 3D view, so you can switch it without scrolling. The **?** beside it shows or hides the help lines on every tab and window (hidden by default). **How to pose** starts folded;
  - **Animation**: **Set** and **Number** (the same fields as on SF Export: change them on either tab; the button beside Set takes both from the animation on screen, 2.5.71), Start / Loop / End, **New...**, **Copy From File...**;
  - **Pose with Handles (IK)**;
  - **Poses...** and **Attach...**, which each open their own window.
- **SF Cues**: the cue markers of the clip you are working on.
- **SF Scene**: a short summary of the scene being built (pack, scene, shape, how many clips each part has), **Preview Scene**, **Write Scene to Pack**, and **Open Scene Builder**.
- **SF Export**: Target, Export Path, the set name fields (its **Start / Loop / End** switch the animation like SF Model's buttons, 2.5.72; **Whole** only names the file), **Export OSF Clip** and **Save/Export Set**. A grey line says whether Pivot at Contact Point is on; it is set in Attach.

The windows opened from SF Model (2.5.65; they were tabs before):
- **Poses**: the **Pose Library** (Save Pose, your saved poses, the game poses; each goes on the current frame), then **Load Game Pose...** for a whole-rig fresh start, and the Take box.
- **Attach**: everything about attaching one model to another, in the order you use it: **1. Markers**, **2. Pivot at Contact Point** (its On tick, Target, Contact Bone and And Bone, the animation's Hold and Contact Frame, Partner), **3. Bone Track**, **4. Hands On**, **5. Props**.

Sections with a small triangle fold. **Write Scene to Pack** asks first and says whether it adds a new scene, updates one, or REPLACES a scene that plays other clips; it also warns when the Id or Name says one size and the clips are another.

The sidebar keeps the tab you clicked last; a button cannot switch tabs (Blender 3.6 has no way to do it from a script). Drag the sidebar's left edge to widen it. The width is saved with the .blend.

**Open Scene Builder** (SF Scene) opens the whole scene editor in a second Blender window, as a Properties editor on its Scene tab:
- Only the **Scene Builder (Stellar Scene Forge)** panel shows there; Blender's own Scene panels are in every other Properties editor as usual.
- Drag the window to your second screen. It is saved with the .blend and comes back when you open the file. File > New closes it; press the button again.
- When the window is 1100 pixels wide or more, Start, Loop and End sit side by side; narrower, they are stacked.
- Pressing the button while the window is open opens no second one; look behind the main window or on your other screen.
- The same panel is also on the Scene tab of any Properties editor.

### Remembered folders
Every file picker opens where that kind of file was last used: pack files, the clip export folder, game poses (PoseCapture) and .blend files the add-on saves. The folders are listed, and can be edited, under **Edit > Preferences > Add-ons > Stellar Scene Forge > Remembered folders**. They are also kept in `%LOCALAPPDATA%\StellarSceneForge\folders.json`, so they survive a restart and a new .blend even when Blender's Auto-Save Preferences is off. On first run the FFA pack folder, its `clips` folder and `Documents\My Games\Starfield\PoseCapture` are used when they exist. The **Pack File** and **Export Path** fields have their own folder button for this. The arrow beside **Load Game Pose** lists the captures in the game pose folder, newest first, each marked take or pose; picking one loads it with the usual options (change them in the Redo panel afterwards, or use **Load Game Pose...** to set them first).

### Upgrading from SAF Toolkit
Blender knows an add-on by its folder name, and this add-on's folder is now `scene_forge`, so it installs **beside** the old one instead of replacing it.
1. In **Preferences > Add-ons**, find **Animation: SAF Toolkit**, untick it, then expand it and click **Remove**.
2. Install Stellar Scene Forge as above.

Your old `.blend` files open normally. Rigs imported by SAF Toolkit are still recognised, and the export path and file name saved in the file are carried over the first time you open it. SAF's bone dictionary manager is gone: OSF matches clip bones to the actor's skeleton by name and needs no dictionary.

---

## Usage

### 1. Import a model
* **Race:** the race folder.
* **Variant:** the subfolder (e.g. Male / Female), when the race has them.
* **Model:** the `.gltf` to import.
* Click **Import Model**.

### VCO bodies
Requires VCO installed (through Vortex, or in the game's `Data` folder), the game installed (the head is the game's own mesh; set **Starfield Data Folder** in the preferences if it is not in the usual Steam folder), and the **Starfield Geometry Bridge** add-on enabled.

1. In the **Bring In a Model** box (SF Model tab), pick Race **Human**, Variant **Female** or **Male**, then Model **VCO Female**, **VCO Male** or **VCO Male (erect)** (listed after the templates).
2. Click **Import Model**. The add-on finds VCO by itself (or set **VCO Folder** in the add-on preferences), unpacks the skeleton, body, hands and head into a cache on your machine (`%LOCALAPPDATA%\StellarSceneForge\cache`, changeable in the preferences), and binds them to a rig built from VCO's own `skeleton.nif` plus the face bones of its `skeleton_facebones.nif`, with the game's bone names. The head is the game's base head (VCO ships none), attached to the neck like the SFF Body template's; the eyes are a separate game mesh and are not imported.
3. Pose the rig; the body follows. The body is not selectable, so clicks land on the bones.
4. VCO's `TF_*` physics bones sit on hidden bone layer 2, the 46 `faceBone_*` bones on hidden bone layer 3, and helper bones nothing deforms under (cameras, weapon and backpack points, tail stubs) on hidden bone layer 4. Non-deforming bones draw short (8 cm) so they do not cover the body; COM stays visible. A text block "<name> bones" lists the rig's bones compared with the SFF Body template.

**Licence:** VCO's assets may not be redistributed or modified. This add-on ships nothing of VCO's: it reads your install, copies the needed files unchanged into your local cache, and shows them for posing only. It never exports or alters a VCO mesh and adds no shape keys. The head comes from your game files the same way.

### Switch an SFF Body animation file to VCO
Open the .blend, select the human actor (any part of it; if you have the creature selected and the scene has one human actor, that one is used), and click **Switch Rig to VCO...** (in the Bring In a Model box). Pick the body (VCO Female for a female actor, VCO Male for a male one) and where to save: the result is always saved as a new file (by default `<name>_VCO.blend` next to the original), and the add-on refuses to save over the file you have open. Your original .blend is not changed on disk.

What it does:
- Imports the VCO body where the old actor stands, and moves every animation on the old rig onto the VCO rig. Each bone keeps its world-space movement; positions follow VCO's own bone lengths, and the hips keep their travel.
- The new curves keep the old keys on the same frames, with the same handles (auto-clamped handles become Aligned so the curve shape is kept exactly), so you keep animating as before.
- The action keeps its name, so **Export OSF Clip** writes the same clip names. The old action stays in the file as `<name> SFF`.
- The old actor is kept, hidden, in the collection "SFF Body (before VCO)". Nothing is deleted; remove it yourself once you are happy.
- Export Target and Partner settings that pointed at the old actor are moved to the new one.
- Bones VCO does not have (the SFF Body's toe bones) are listed in the message and not carried; VCO's game skeleton has no such bones.

### 2. Export a clip
1. Set an **Export Path** (your pack's `clips` folder). Left blank, clips go to the folder you last exported to, or next to the saved `.blend` when there is none yet.
2. **Target:** the top-level object of the actor to export (the template's `Root`).
3. **Name:** fill in Set, Number, Part and Actor and the file name is made for you (e.g. `hug_1_loop_f`); or switch to your own File Name.
4. Click **Export OSF Clip**.

For a two-actor scene, export each actor as its own clip (one clip per role).

### The game's own animations as poses (the bed set)
`python tools/af_to_capture.py --bed "<PoseCapture folder>"` reads the game's female bed clips from its archives (nothing of the game is changed) and writes them as captures: `bed_lie_f` (lying, one pose), `bed_lie_loop_f`, `bed_get_in_left_f`, `bed_get_in_right_f`, `bed_get_up_left_f`, `bed_get_up_right_f`. They show in **Poses > Game Poses**. All share one spot, the middle of the bed, so they join. The walk to the bed is on COM, because OSF drops movement on Root. The game's clips leave the twist bones empty (the game turns them while it plays), so the tool fills in their shares. Their arm joints sit up to 1.4 cm off the body's, so loading one keeps the rig's own bone lengths (2.5.70; before, the elbow creased when the arm was moved with the IK on). Turn the bed prop 180 degrees about Z so the pillow is under her head. `--list <word>` lists other clips; any of them can be converted by its path.

### Save Pose and the pose list (the Poses window)

Poses you save are kept outside the .blend, so every file you open lists them. The folder is set with the folder button (**Library Folder...**) in the Poses window, or in the add-on preferences under **Pose library (saved poses)**. At first it is `D:\Dev\Starfield\work\animation\Poses`, or `%LOCALAPPDATA%\StellarSceneForge\poses` when the work folder does not exist. Each pose is one small file, `<rig>__<name>.sfpose.json`.

A pose belongs to the kind of rig it was saved from: VCO Female, VCO Male, a grub (LarvaA), a heatleech (ParasiteA) and so on. The list shows only the poses for the Target's kind.

**Save a pose:**
1. Pose the Target as you want it, with or without IK Legs and Arms.
2. On SF Model click **Poses...**, then **Save Pose...**.
3. Type a name and click OK.
What is saved is the pose as it looks in the viewport, handles included.

**Put a saved pose on a frame:**
1. Go to the frame, in the animation you are working on.
2. Click the pose's name in the list.
- With IK Legs and Arms on, the handles are placed so the body matches the saved pose.
- With it off, the bones get the saved values.
- With **Key it** ticked (the default), that frame is keyed. No other frame is touched.
- Untick **Key it** to try a pose without keying. It goes away when you change frame.
- Tick **Selected bones only** to change only the bones you have picked. A picked foot or hand handle counts as its whole leg or arm.
- The X beside a pose deletes its file after asking.

**Game poses:** the captures in the game pose folder are listed under **Game Poses**. Click one to put it on the current frame the same way, with the IK on or off; a recorded take gives its first frame. **Load Game Pose...** below is unchanged: it poses the whole rig from scratch with the IK off, and loads takes as animations.

### Trim a recorded take to one loop
Record the take a little longer than one cycle (PoseCapture), then:

1. **Load Game Pose...**, pick the take's `.json`; tick **Recorded take as action** and **Trim to one loop** (choose **In place** or **With travel**). With **Play take on the rig** (on by default) the take's action becomes the rig's active action, the scene's frame rate is set to the take's (e.g. 60 fps) and its frame range to the action; an action the rig already had is kept with a fake user and named in the report. The **Take** box says whether the take is playing on the rig; if not, **Play Take on Rig** puts it back. The keyed bones are selected, because the Dope Sheet and Action Editor show only selected bones' keys by default (**Only Show Selected**). The report and the box give the largest move of any main bone; a standing idle moves about a centimetre, which is hard to see in playback.
2. The add-on finds the cycle: the frame where the main body bones (not cloth, face or helper bones) come back to an earlier frame's pose, moving the same way. It cuts the action to frames start .. end-1 and keys the start pose again at the end's time, so the last key flows into the first. The action is marked cyclic, with its frame range set.
3. The **Take** box under Load Game Pose shows what it chose: start and end (recorded frame numbers, 0 = first), the cycle length in seconds, and the worst bone mismatch at the join in degrees.
4. To choose by hand, set **Start** and **End** and click **Re-trim**; the take is cut again from its file without loading it again. **Find Loop** searches again (using **Join limit**); **Whole** puts every recorded frame back.
5. If no cycle comes back within the join limit (10 degrees by default), it says so and nothing is trimmed. Record at least two full cycles: a standing idle recorded for 3 s held no repeat at all.
6. **With travel**: the actor's travel over one cycle is kept. The last key is the start pose carried on by that travel, and the report gives the travel in metres and the turn in degrees. Playing the action on repeat jumps back by that much; the travel is never zeroed without telling you.

### Pose a creature at its in-game size
For a scene that plays at one creature size (e.g. a Xenogrub nurse version at 0.60):
1. Pick the creature's top object as the **Target** on SF Model, pick its stage in **Size**. The sizes are FF's: Xenogrub Newborn 0.60, Juvenile 0.75 and Adolescent 0.90; Heatleech 0.50, 0.67 and 0.83; Terrormorph and every other creature 0.20, 0.47 and 0.73; Adult 1.00 for all; or **Custom** to type any size and click **Set Size**. The creature shrinks evenly about where it stands, the way the game scales it.
2. Pose and animate at that size: what you see is what plays.
3. Export as usual. The clip carries no scale; the export message says the size it was posed at, and the scene's size window should match it.

**Adult** then **Set Size** puts it back to full size.

**Sizing with the IK on (2.5.39).** Set Size, or S on the actor's top object, works with every IK on, in either order: IK first and then sized, or sized first and then IK added. This covers IK Legs and Arms with the Body handle and the IK Body Curve, on every creature.
- Every bone and the mesh show at their full-size place times the size, and nothing stretches.
- The clip is the same at any size.
- **Before 2.5.39** the actor broke when sized. The Body handle's hold on COM dropped the size, and the body curve stayed at the size it had when the IK was added.
- **Files with IK from before:** they mend themselves when opened. The IK box then says "IK updated (sizing with the IK on)"; save to keep it. No key changes.

### One .blend, a set per size (2.5.61)
**SF Model** has a button per size of the young, with FF's sizes for its race: Newborn, Juvenile, Adolescent, Adult. One click works on that size: every actor goes on its animations, the young is shown at its size, and the Set name, Part, cue markers and timeline follow. A button with a + has no set yet; it asks, then makes one.

1. Name the first set as usual (`heatleech_carry_1`) and pose it at its size.
2. Click that size's button. With the young already at that size the box offers **Use these**: the animations are renamed `heatleech_carry_newborn_1`, with no copy.
3. Click the next size and OK. Every animation of the set is copied (`heatleech_carry_juvenile_1`, `..._x`), with its keys, cue markers and contact settings. Adjust the poses for the new size; the other sizes' animations are not touched.
4. **Save/Export Set** writes the size you are on. A size's clips are always written with the young at that size, whatever the view shows, and the view's size is put back.

- The size comes from the name, so a set named by hand with the stage as its last word works the same.
- The creature is the Target when it is one, else the only creature in the file. With two creatures, pick the young as the Target.
- Red lines say when an actor is on another set's animation or the young is at another size; click the size's button to put both right.
- A bone holds one Bone Track link in the whole file, so links stay with the set they were made in.
- Move the young with its bones or its Body handle, not its top object: the top object's place is shared by every size.
- Each size needs its own scene in the Scene Builder; its size buttons put the size tags on.

### Shrink a body part, gaps included (2.5.62)
With **IK Body Curve** on (Xenogrub and Heatleech), scaling a bone made the skin smaller but the curve kept the bones as far apart as before, and everything after the bone shrank with it. **Turn On Shrink**, in the IK box, changes that for the rig: a body bone's scale is the size of that part alone, and its bones pull together by the same amount.

1. Click **Turn On Shrink** once per rig. It works in every animation of the rig.
2. Go to a frame. In Pose mode pick the body bones, or an orange handle for its whole part (Head, Tail, a tip; Body for all).
3. Set **Part Size** and click **Shrink Picked**. It is keyed on that frame, and the size before is keyed on the keyed frame before, so the change runs between those two.
4. Later, with the same bones picked, go to the frame where it should be normal and click **Back to 1.0**. To hold a size for a while, click Shrink Picked on the last frame of the hold too.

- S and I on a body bone do the same by hand.
- Scale keys from before keep every bone's size on their keyed frames, but their gaps close now, so look at those frames again. With a handle scaled unevenly (different X, Y and Z) the sizes there change a little too; the button names those animations.
- The rest of the half slides along the curve to close the gap; the handles stay where they are.
- Remove takes it off with the IK and keeps the look as plain keys. After adding IK again, click Turn On Shrink again.
- IK Legs and Arms (VCO bodies, Terrormorph, Quadrupeds) does not have it yet.

### Pivot at Contact Point (creatures that must meet her at any size)
OSF places each actor's origin at the scene anchor plus the role's `offset` (metres, not scaled), and the actor's scale shrinks the clip's own travel. A grub at scale 0.6 that travels 50 cm to her chest in the clip only travels 30 cm and misses. Re-rooted, its contact point sits at its origin and the role's offset puts that point on her, so newborn, juvenile and adult all meet at the same place.

1. Author both actors in one `.blend`, touching where they should.
2. Export her clip as usual (her origin is the scene anchor).
3. On SF Model click **Attach...**; in **2. Pivot at Contact Point**: tick **On**, pick the creature as **Target**, and set:
   * **Contact Bone** (and **And Bone**): the creature's point. With two bones the point is halfway between them. For the Xenogrub it is halfway between `L_Mouth1` and `R_Mouth1`, his pick: ticking the pivot fills both in, and with both fields empty that is what is used. Change either field as you like.
   * **Hold:** **Every Frame** (the point stays put all clip, the body moves around it; for latched contact such as nursing) or **At Contact Frame** (one shift so the point is exact on that frame; travel before and after keeps its shape).
   * **Contact Frame:** the frame where they meet.
   * **Partner:** her rig or top object plus a **Partner Bone**, or a marker empty on her such as `L_Nipple`. Leave the bone blank to use where the Contact Bone is on the Contact Frame.
4. **Export OSF Clip.** The message, and the text block "Scene Forge contact offsets", give the creature role's line, e.g. `"offset": {"x": -0.1058, "y": 0.0796, "z": 1.3184, "heading": 0.0}`. Put it on that role in the scene file.

The offset is in her frame: x to her right, y in front of her, z up, metres; heading is the creature's turn relative to her, degrees. This is exact while the contact point stays roughly still during the clip.

**Each part has its own contact (2.5.42).**
- **Hold** and **Contact Frame** belong to each animation. The box shows them for the animation now on the actor that has the Contact Bone, e.g. "For 'xenogrub_nurse_1_loop_x'". A nursing set is usually:
  - Start: At Contact Frame, its last frame (the latch);
  - Loop: Every Frame;
  - End: At Contact Frame 1 (it lets go after).
- **Older animations:** one you have not set yet shows and uses the box's values from before 2.5.42. Changing a field sets it for that animation only.
- **The frame must be inside the animation.** An At Contact Frame outside it refuses that clip and says so; before, it was silently moved to the clip's last frame.
- **Only the creature is re-rooted.** Pivot at Contact Point re-roots only the actor that carries the Contact Bone. Her clips (the Partner's actor) are written as they are. Before, Save/Export Set tried to re-root hers too and failed them.
- **The offset is measured on her matching part.** Save/Export Set measures the offset with her animation of the same part on (her Loop for the grub's Loop), on that part's Contact Frame.
- **Stray IK keys no longer drop an animation.** An animation that keys IK handles its rig does not have (e.g. her SSF_IK_L_Hand on the grub's Start) is no longer left out as fitting no actor. The handles are named in the message and left out of the clip.

**Markers on her skin (2.5.42).** A VCO female gets four markers on the skin: `L_Nipple_Marker`, `R_Nipple_Marker`, `Front_Opening_Marker` and `Back_Opening_Marker`.
- **Where they come from:** VCO Import and Switch Rig make them. For files from before 2.5.42, press **Add Markers** in **1. Markers** of Attach.
- **What they are:** small spheres you can select and pick as the **Partner**.
- **How they follow her:** each is carried by three vertices of her body mesh, so it stays on the skin as she bends (within 1 mm on his nurse file, frames 1 to 180).
- **Why not her bones:** her L_Nipple bone sits about 5 cm inside the breast, and the openings' bones drift off the skin when she sits.
- **Switch Rig:** a Partner on the old body's `L_Nipple` empty moves to `L_Nipple_Marker`.
- **Clips:** markers are never in a clip.
- **Morphs:** the game's breast and belly morphs (milk, pregnancy) are not in Blender, so no marker can follow them. Pose the latch at the fullest shape the scene is used with.

### Bone Track (2.5.43)
**Attach > 3. Bone Track** tells a bone on any rig to track a point.

1. Pick the **Rig** and its **Bone**. For the grub that is usually its head handle `SSF_IK_Head`; for her hands, `SSF_IK_L_Hand` / `SSF_IK_R_Hand`.
2. Pick the **Point**: a marker on her skin (`L_Nipple_Marker`), or another rig, then its **Point Bone** (the grub's `C_Head`).
3. Pick **How**:
   - **Follow** (the usual one): the bone keeps the pose it shows now and moves with the point from here on, as if held by it. Pose it as before; your moves sit on top of the hold.
   - **Move only (2.5.46):** the bone goes as far as the point goes, and does not turn with it. Its own keys (and its parent's) play on top, so you can still key and pull it. A bone that hangs off another (the grub's head on its body) keeps its distance to the point whatever its parent does. With Move only you can also pick an **And Point Bone**: the point is then halfway between the two (the grub's `L_Mouth1` and `R_Mouth1`).
   - **Stick:** the bone's head goes onto the point.
   - **Aim:** the bone points at the point.
4. **Link.**

- **Nothing is keyed and no key changes.** The tool only sets the link.
- **Removing it:** each link is listed under the button with an **X**. One click takes it off, and the bone shows its own keys again.
- **Clips:** a clip shows what the link shows. With the IK on, the IK bake writes it; without, the export samples it.
- **Props (2.5.49), Attach > 5. Props:** on SF Model > Bring In a Prop, pick a Model (Breast pump, a wooden or office chair, a stool, or any .nif path in the game's archives) and click Import Prop. The model is read from the game's own archives into the cache (nothing of the game is changed) and comes in through the Starfield Geometry Bridge as one empty (the prop's root; click that) with its pieces under it. Import twice for two pumps (ids pump, pump2).
  - Attach: pick the Prop, a Rig and a Bone, click Attach Prop. It rides the bone from then on, keeping where it is; tick "On the bone" to put it on the bone's head. With "And Bone" it starts halfway between the two bones and rides the first (in game a prop rides one bone, so the midpoint becomes that bone plus an offset). Move or turn the prop to set its offset; the list shows the offset, a copy button for its OSF props entry, and X to take it off.
  - **A bone per part (2.5.52).** Attach Prop puts the prop on the bone for the part shown now (Start, Loop or End). Click Start, attach each pump to her wrist (`L_Wrist`, `R_Wrist`); click Loop, attach them to `TF_Nipple_L` and `TF_Nipple_R`. A part with no bone of its own keeps the one of the part before it (End takes the Loop's). The Start / Loop / End buttons and Play Set move the props onto each part's bone. The row under each prop shows the bone per part, "(as before)" when it is the part before's. In the scene, each part's node attaches the prop to its own bone with its own offset; the game moves the prop to the new node when the next part starts (OSF re-parents a prop attached again). For no jump when the Loop starts, pose her hands at the Start's last frame so the pumps sit where the Loop puts them.
  - **Exports keep each part's bone (2.5.53).** Save/Export Set and Export OSF Clip no longer change a prop's bones: while a clip is written the rig is renamed "Root" and its animations get temp names, and 2.5.52 swapped the props then, kept the wrong bone as the part's and named the rig "Root". A part's entry that names a rig no longer in the file (that "Root") is taken as the prop's own rig and repaired the next time the part is shown; the scene writer reads it the same way.
  - **Morph Follow (2.5.54).** In a Start, Loop, End scene each part has a **Hands follow chest** tick (Scene Builder, under the part). When a part is ticked (or, as before, a prop rides a TF_ bone there), Write Scene to Pack also writes `ffa.morphfollow.json` beside the pack (never inside it). FF reads it to bend her arms in game so her wrists (and the props in her hands) move with her chest when her body morphs. `bones`: for L_Pecs and R_Pecs, every VCO body morph that moves her nipple on that side by more than 2 mm at 1.0, as the weighted average shift of the skin TF_Nipple_L/R carries, in the chest bone's rest frame, metres. Measured from VCO's own body morph file (her Blender body has no shape keys), read with Geometry Bridge. `clips`: each such part's clip (spelled as the pack spells it) with its scene, part and `arms`: `{clavicle, chain: [upper arm, forearm, wrist], with: chest bone}`, for the wrists holding a prop there (both if none). `scenes`: the parts and arms per scene; Load Scene ticks the parts from it. Other scenes and clips, and keys it does not know, are kept; nipple-bone tables from the first design are dropped; a backup is made before each change; nothing is written when nothing changes.
  - **Start and End fade in and out (2.5.55).** With the Start or End ticked Hands follow chest, its clip entry gets a `weights` curve `[[seconds, weight], ...]` so FF's arm IK fades in as the cups reach her nipples and out as they leave, instead of snapping on when the Loop begins. Worked out every 2 frames from the cup-to-nipple distance at the Blender body's size: where her nipple sits in each prop's frame on the Loop's first frame (the seat), and how far it is from that spot in the Start or End. Weight 1 at 1 cm or less, 0 at 10 cm or more, smoothstep between; the farther cup sets it. The Start ends at 1 and the End starts at 1, to meet the Loop, which has no curve. Straight runs are left out. The part and frame shown are put back. Tick all three parts for a scene like pump_milk_1.
  - **Beds (2.5.55).** The prop importer offers five beds as references (scenery to line her up with, not written to the scene): double, single, ship, luxury and futon. Mattress tops at the middle of the bed: double 0.62 m, single 0.60, ship 0.60, luxury 0.61, futon 0.10.
  - **Cues belong to their part (2.5.54).** Cue markers sit on the timeline, which every animation shares; before 2.5.54 an export of whichever part was shown took the timeline's cues, so an End written while the Loop's beats were on the timeline got the Loop's cues. Now each animation keeps its own cue markers: switching Start / Loop / End (or the animation in the Action editor) keeps the timeline's markers on the animation left and shows the new one's. A clip written with no cues records none, so an older list for it is not used. Opening a file from before: every-loop cue markers go to the set's Loop, and a Start or End clip whose recorded cues are a copy of the Loop's records none.
  - **Posing a prop.** Click the arrow button on the prop's row (Select Prop): its root is selected, so G moves it and R turns it in the 3D view, like any object. Clicking the model itself selects one of its pieces, which you should not move. Where you put it is kept for the part shown (it rides the bone from there). A prop is never keyed; it moves only with its bone. Detach (X) in a part forgets that part's own bone; the part then takes the bone of the part before.
  - Chairs are references: they stand at the scene origin, are never carried and never exported. "References as wire" shows them as wire.
  - Props are never in a clip. A bone carrying a prop keeps its channels in the clip (physics bones excepted).
  - The copy button (Copy OSF Entry) refuses a prop whose Form is empty or not a form like `Starfield.esm|0x0000A4D3`, and says so (2.5.51); the game rejects an empty form.
  - Not yet: the Scene Builder does not write the props template and attach/destroy actions; the copied entry's form is a placeholder for the pump item, and the axes of OSF's position/rotation are unchecked in game.
- **Start / Loop / End (2.5.48):** SF Model has a button per part of the set. One click puts every actor on that part's animation, sets the timeline to its frames (Blender never does this when you pick an animation in the Action Editor), jumps to its first frame and sets the export Part. A part with no animation yet is refused and nothing changes. The set is the one in the Set and Number fields (SF Model or SF Export, the same fields), or the Target's animation when Set is blank. When the animation on screen is of another set, a line says so. Every animation of the set gets its shield (fake user), so the one you switch away from is never dropped when you save (2.5.49).
- **A part is as long as the keys you see (2.5.72).** The IK keeps hidden helper bones (SSF_IK_chain_*, SSF_IK_on_*, ...) that the Dope Sheet does not show. Keys on them past a part's own last key (his belly_hold_crouch Start, 12-21: keys to 30, helper keys at 60) made the part, the timeline and the exported clip that long. Switching to a part and Export Clip now take those helper keys out; every frame you can see keeps exactly its pose, and the message says how many were removed. A range set by hand (Manual Frame Range) is left as it is.
- **One animation per link (2.5.47):** a link acts only in the animation its rig played when you made it. The list shows "only in <animation>" under each link, with "(off now)" when another animation plays. Switch to Start and the Loop's links are off; Start's clips carry nothing of them. To use a link in another animation too, make it again there. Links from 2.5.46 files take the animation each rig plays when the file is opened, so open such a file on the animation the links were made on (or link them again). Renaming the animation keeps its links (2.5.49); a link whose animation is no longer in the file shows a red line: link it again on its animation. A link that is off still counts for Blender's order of work, so two links in different animations must not make a loop (A follows B in one, B follows A in another).
- **Physics bones (2.5.46):** a clip leaves the `TF_` physics bones out so the game's physics moves them. A physics bone you link (her `TF_Nipple_L` pulled by the grub's mouth) goes into the clip, with the `TF_` bone it hangs from (`TF_Breast_Lower_L`); in that animation the game's physics does not move those two. Every other `TF_` bone stays out. With nothing linked, clips are as before. "Keep physics bones" is not needed for this.
- **Example, his grub (2.5.46):** Attach > 3. Bone Track. Rig `Xenogrub Rig`, Bone `SSF_IK_Body`, Point `HumanFemale VCO`, Point Bone `L_Wrist`, How **Move only**, Link: the grub's body goes with her hand (and her breathing). Then Rig `HumanFemale VCO`, Bone `TF_Nipple_L`, Point `Xenogrub Rig`, Point Bone `L_Mouth1`, And Point Bone `R_Mouth1`, How **Move only**, Link: pull the grub's head and her nipple comes along.
- **Following a marker:** Follow to a marker on her skin holds the bone that carries that skin (`TF_Nipple_L` for `L_Nipple_Marker`). It is the same move, without a loop through her body mesh that Blender cannot order when her hands also hold the grub (2.5.44).
- **Without the add-on:** links are ordinary Blender constraints named "SSF Track". They keep acting even with Scene Forge removed or switched off. To be rid of one then, delete the "SSF Track" constraint in the bone's Bone Constraints tab.

**Attach > 4. Hands On (2.5.44)** attaches her hands to what she holds:
1. Pick **Her rig** and, in **Holds**, the grub. If Holds is empty, the nearest bone of any other actor is used.
2. Press **Attach Left Hand** or **Attach Right Hand** on the frame where her hands are where they should hold it. Each hand handle (with the IK on; the wrist without it) follows the grub's bone nearest it, from the pose it shows. Nothing moves and nothing is keyed. When the grub moves, her hands go with it and the arms follow by IK.
- **On and off:** the tick beside each hand turns the hold off (her own keys show) and on again, and the link is kept. **X** removes it.
- **It acts on every frame of the animation.** Attach in the part where she holds it (the Loop). In a Start where the grub crawls in from far away, her arms would stretch toward it before the latch.


**New Animation...** (Bring In a Model box, above Load Game Pose) starts a new animation on the Target's rig without losing the one it had:

- a fresh, empty action, named as you type it (spaces become `_`); the name also goes into Export Clip's **File Name**, so the export needs no typing. A name already used by an action in the file is refused;
- the action the rig had is kept in the file (fake user), never deleted. Its cue markers are taken off the timeline and stored on it (`ssf_cue_markers`); other markers stay;
- the last loaded take is cleared (no Take box), and the frame range becomes 1 to **Length (frames)**;
- **Start From**: the current pose, a game pose from the game pose folder (a take: its first frame), or the rest pose. It is keyed on every bone on frame 1.
- **Kinds (2.5.67).** The box asks what you are making, makes every animation it needs for every actor, named by the set rule, and lists them before you press OK:
  - **Start, Loop, End:** three parts per actor, each with its own length.
  - **Stages:** numbered clips played in order (`undress_1`, `undress_2`). The part buttons become Stage buttons, and SF Export gets **Save/Export All Stages**.
  - **One clip:** one clip per actor. **Emote:** one clip for the Target alone.
  - **Add a part:** a missing Start, Loop or End, or the next stage, for a set already in the file.
  - **Own name:** one clip per actor, named as typed (how it worked before).
  - Number is filled with the next one no animation in the file and no clip in the export folder uses.
  - A part you have not touched starts where the part before it ends: it is keyed again each time you show it, until you change it. A part you have changed is never touched.
  - A part no actor is animated in yet is left out of Save/Export Set, and the message says so.
  - It warns when an actor has another actor's animation on it.
- **Saved sequences (2.5.69).** **Save Sequence...** (SF Model > Animation, or the Poses window) keeps the set's Start, Loop and End in the pose library, for every .blend: every actor or the Target only, the parts you tick, and their cues.
  - Use one with **New... > From saved**, or click it in the Poses window. Pick the parts; they are copied into the new set under its own names. Tweaking a copy never changes what is saved.
  - It goes on an actor with the same body or creature. An actor the sequence has nothing for gets empty parts from its pose now.
  - A saved part can also fill one empty part of the set you are on (for example only the Loop). It never goes over a part you have animated.
  - With the same IK handles in both files you get your own keys back exactly. Otherwise it is rebuilt with a key every 3 frames, and the message says so; add the IK (or Turn On Shrink) first to avoid that.
  - Bone Track links and props are not part of it. The message names the links that were on when it was saved.
  - Files: `<name>.sfseq.json` and `<name>.sfseq.blend` in the library folder.
- **Every actor at once (2.5.41).** One New Animation starts a new animation on every actor in the file, each keyed on frame 1 with the pose it shows when you press the button. So at the end of a start part, one press begins the loop for her and the grub together, each where the start left it.
- **Copy From File (2.5.56).** Animate > **Copy From File...**, with the Target set: pick a .blend, then a set from it. The file is read without opening it, and only animations whose keyed bones fit the Target's rig are offered, so another actor's animation never comes in (xenogrub_nurse_1_end is the grub's End; hers is xenogrub_nurse_1_end_f_vco, and that is the one offered). The Start, Loop and End are copied in and renamed to this file's Set and Number (heatleech_nurse_1_start, _loop, _end); the Start goes on the Target, the other actors keep their animations. Each part's cue markers come with it (from any animation of that part in the set, or the timeline there), and the Hands follow chest ticks when that file has any. An animation of the new name already here is not overwritten unless **Replace existing** is ticked; then the old one is kept as ..._replaced.
- **Export folder carried between files (2.5.57).** A .blend with a blank Export Path takes the folder clips were last exported to (or last picked), and shows it in the field; the Scene panel's pack does the same with the last pack loaded or written. A path saved in the file always wins. Only a folder he used counts: with none, a blank path still exports beside the .blend.
- **Every part of an actor has the same joints (2.5.58).** OSF blends from the pose on screen only between clips with the same joints; otherwise it starts from the engine pose and she pops (his xenogrub nurse run: her Loop had 200 joints, Start and End 198). A physics bone a Bone Track link keeps in one part (2.5.46: her TF_Nipple_L pulled by the grub's mouth in the Loop, with TF_Breast_Lower_L) is now kept in every part of that actor in Save/Export Set, so that breast is held by the clip in the Start and End too. The report names the bones; a set whose parts still differ gets a WARNING naming the joints.
- **Pivoted roles get their offset (2.5.58).** A clip exported with Pivot at Contact Point now carries a mark with the role offset. Write Scene to Pack fills a role left without an offset whose clips were pivoted (the clip's mark, else the offset recorded in the .blend at export) and names it in the report; with no offset known it refuses, saying to export again with Partner set or to tick Offset. Older grub clips are found by the grub's mouth sitting at the clip's origin.
- **One pivot for the whole set (2.5.58).** With Pivot at Contact Point, a set's Start pivots at its last frame and its End at its first, where they meet the Loop, whatever each one's own Contact setting says (his End held the mouth on every frame, so in game the grub stayed in her lap instead of going back to the floor). One role offset then puts every part where it is posed. The export note says where each part pivots, and warns with the distance when a Start or End does not meet the Loop at the same point. His saved Contact settings are not changed.
- **Young follows chest (2.5.59).** A per-part tick beside Hands follow chest on a Start, Loop, End scene. Write Scene to Pack finds the young through her TF_Nipple Bone Track link (the grub's mouth, the leech's head) and writes, in ffa.morphfollow.json: on her clip of each ticked part "chest" (the pec on that nipple's side and her bones from under Root to it), on the young's clip "young" (the pec and the young's top bone under Root, COM), and on the young's Start and End a "weights" curve (1 with its linked point on her nipple, 0 at 10 cm, measured against the Loop's first frame). MARS moves the young with her nipple's morph shift. Load Scene ticks it back from the file; a clip with both arms and chest keeps both.
- **The young's follow bone is keyed (2.5.60).** OSF gives MARS no slot for a joint a clip does not key, so the young could not move where its COM had no keys (the leech's clips). With Young follows chest ticked on a part, the export keys the young's top bone under Root (COM) at its rest pose in that part's clip when the clip has no channel for it, and says so in the export note. Write Scene to Pack warns for each young clip in the pack that still does not key it, saying to export the set again first.
  - The name you type goes to the Target. Every other actor gets it with its actor token, as Save/Export Set reads it: `xenogrub_nurse_1_loop` for her, `xenogrub_nurse_1_loop_x` for the grub. A name off the set rule gets `_x` (and so on) on the end.
  - The IK handles are keyed too, so IK legs and a body curve hold their pose.
  - Start From (game or rest pose) applies to the Target only; the other actors always start from their pose now.
  - If any of the names is already taken, nothing is done and the message says which.
  - **Target only** makes it on the Target alone, as before 2.5.41.
  - Before 2.5.41 it jumped to frame 1 first, so pressing it for a second actor gave that actor its old animation's frame 1, not the pose it showed.

The model stays as it is. Save the .blend yourself to keep the work; every action, old and new, is in it.

### Clip sets: names, Save/Export Set and sources

**Names by rule.** The Export box names clips `<set>_<n>_<part>_<actor>.gltf`, for example `seed_drain_1_start_f.gltf`, `seed_drain_1_loop_x.gltf` or `seed_drain_1_end_f_vco.gltf`.
- **Set** and **Number**: the arrow button fills them from the Target's animation name, and New Animation fills them by itself (`seed_drain_1_start` gives Set seed_drain, Number 1, Part Start). The + button gives the next free number.
- **Part**: Start, Loop, End, or Whole (no part in the name).
- **Actor**: taken from the rig unless you untick it. `f` or `m` is a human body, with `vco` added for a VCO body; `x` is a creature; a digit marks a second actor of the same kind (`f2`).
- **Own file name** brings back the plain File Name field.
- The line under the fields shows the file that will be written.

**Save/Export Set** writes every animation of the set in this file, for every actor, without switching animations by hand.
- Name the animations like New Animation does: `seed_drain_1_start`, `seed_drain_1_loop`, `seed_drain_1_end`. A second actor's get its token: `seed_drain_1_start_x`.
- Cues do not depend on the Target (2.5.63): an animation with no cue markers of its own is written with those of the other actor's animation of the same part, so the cues can sit on either actor.
- An animation without an actor token goes to the actor whose rig it fits. Each clip gets that animation's own cue markers (New Animation keeps them on it); the timeline and the rig are put back afterwards.
- Then it saves the set's source. **Save this file** (the default from 2.5.32) is one file per set:
  - the open file is saved (a plain Ctrl+S save) and recorded as the set's source; no copy is made;
  - a file never saved is saved as `<Source folder>/<set>_<n>.blend` and stays open (if that file already exists, nothing is written: save your file first with File > Save As);
  - if the set's source was another file (the copy an older version made in FFA), the message names it. That file is not changed; delete it when you no longer need it.
- **Save a copy** is the way before 2.5.32: it saves `<Source folder>/<set>_<n>.blend` (first default `D:\Dev\Starfield\work\animation\Animations\FFA`):
  - the open file is the source: a plain save;
  - the file was never saved: it is saved as the source and stays open;
  - another file (a base file) is open: a copy is saved as the source and your file is left as it is. Later Save/Exports from that same file may update the copy;
  - if the source exists and was not made from the open file, nothing is written and the message says to use Open Source.
- Each clip's source is noted in `<pack>.sceneforge.json` beside the pack, for example `ffa.sceneforge.json`. OSF reads only `*.osf.json` and `*.sounds.json`, so it never reads this file. The set's source file is also noted in `sceneforge-sources.json` in the Source folder. Older notes that point at a copy still open it.
- **Warnings** (in the Export box and in Save/Export Set's message):
  - one animation on two rigs, or an animation on a rig it does not fit (picked from the Action list on the wrong actor);
  - an animation name that nearly follows the rule but not quite. A space or a stray `_` (`xenogrub_release_ 1_x`) is written under the rule's spelling. A missing part in a set that has parts is written as a whole-scene clip. A misspelt set name or a `.001` copy is left out.

**Scene Builder.** **Pick Set...** above the parts lists only the sets that have a clip for every part and every role (by race and Clips For), and fills them all at once. Under each picked clip:
- **Source:** the .blend it came from, with **Open Source** (save first: opening another file does not ask). It opens the .blend with that clip's animation on its actor.
- **Source: not recorded** (the older FFA clips), with **Link Source...**: pick the .blend; a likely match by name is offered first. Only the note beside the pack changes; your .blend is not moved or changed.

The existing FFA clips group into sets without renaming: `heatleech_birth_f_1` and `heatleech_birth_x_1` form "Heatleech Birth 1", and `xenogrub_birth_f_1_vco` is that set's VCO body.


### Every clip is checked before it is kept

Export OSF Clip and Save/Export Set run the same check as `tools/check_clips.py` on every clip they write. The check fails a clip when:
- the export root has a rotation, scale or matrix;
- the body animation is not first;
- an IK bone is in the clip.

A clip that fails is not left in the folder. The clip that was there before stays, and the message starts with "N OF M CLIP(S) FAILED", names the clip and says why. It shows as an error, not a passing note.

Keys on the rig object itself are fine when they only hold its rest, as Insert Keyframe in Object Mode makes them (the "Object Transforms" group in the Graph Editor). They are left out of the clip. If the rig object really moves or turns in an animation, that clip is refused: key the bones under it instead, or delete the rig object's own keys.

### Play Set: Start, Loop and End together

**Play Set** (SF Export, under Save/Export Set; also on SF Scene) plays the set back to back in the viewport, at the scene's frame rate: Start once, then Loop as many times as **Loops** says (3 unless you change it), then End. Every actor in the file that has an animation of the set plays its own at the same time. The set is the one Save/Export Set writes (the Set and Number fields, or the Target's animation name).

1. Make sure the animations are named by the set rule (New Animation does this: `seed_drain_1_start`, `seed_drain_1_loop`, `seed_drain_1_end`, with `_x`, `_f` and so on per actor).
2. On SF Export, check Set and Number (or leave Set blank with an animation of the set on the Target).
3. Set **Loops**, then click **Play Set**.
4. The 3D view's header and the panel say what is playing, e.g. "Playing seed_drain_1: Loop 2 of 3, frame 14".
5. Click **Stop** to end early. It also stops by itself after End.

When it stops, everything is as it was:
- each rig's animation and its pose (a pose you changed without keying it too);
- the frame range and the current frame.
Play Set does not put any animation on a rig or move the timeline: it reads each part's keys and shows them as the pose. So no NLA strip, action or key is added or changed (the test compares the whole file before and after). Bone Track links follow the part Play Set shows (2.5.51): a link made in the Loop is off while the Start and End play, exactly as when you switch to that part with the Start / Loop / End buttons. Before 2.5.51 the links judged by the animation the rig held when you clicked Play, so a Loop link stayed on in the Start and pulled her nipple to the grub's far-away mouth.

Other points:
- A part the file has no animation for is skipped, with a line saying so. An actor without one part shows its own animation then, or holds still.
- It works with IK on or off: with IK on, each part looks as it does when that animation is on the rig.
- Saving, Save/Export Set and Export OSF Clip stop it first, so they save and write what was there before you pressed Play.
### Interactions: idles, choices and moves (2.5.122)

One scene the player steers: the actors wait in an idle, a choice (Pet) moves them into another idle, and that idle has its own choices (Stop, Give Treat, Pet Harder). It is one OSF scene in the pack, not a row of loose clips.

- **Idle:** loops and waits. The player's choices appear here.
- **Move:** plays once, from one idle to another or back to the same one. No choices while it plays.

**Making one**

1. Bring in every actor and pose them. SF Model > Animation > **New...** > **Interaction**: a name (siren) and the first idle (stand). Tick **Arrive with a move** for one that plays before it. Every actor gets the animations, and the graph window opens.
2. **Add Choice** on an idle's box adds a choice. It will:
   - **Play once, come back:** one move, like giving a treat.
   - **Start, Loop, End:** a move into a new idle, and a choice there that leads back out.
   - **Go to another idle:** one the interaction has already, with or without a move. This is how branches join up.
   - **End the scene.**
3. **Animate** on a box puts you to work on it: every actor goes on its animation, the timeline on its frames. IK, cues and the rest work as on any animation.

**Using an animation a pack has (2.5.124).** On a box that is not animated yet, click **From a Pack...**. Every actor goes to that piece and the Pack Browser opens. Pick a scene, click **Bring into Blender** on the stage you want, and press OK: the box is already set to put it on that piece. For a piece you have animated, open the Pack Browser yourself and pick the piece in **Put It On**.

An animation set already in the file is used as it is: type its name in **Set** (a set named like the choice, such as `pet_1`, is offered by itself).

**The graph** (2.5.123; **Open Graph** in SF Model or the Scene Builder) is its own window. Blue boxes are idles, grey ones moves, green ones where the scene begins and ends. Each choice is a row on its idle, with an arrow to what it plays. A way back to an earlier box runs under the others in light blue.

- Click a box: the arrows in and out of it light up. The blue frame is the box you are animating.
- Pull from a dot on a box's right to the dot at another box's lower left: it leads there now. Pull a choice to **Scene Ends** to make it end the scene, or pull **Scene Begins** to begin elsewhere.
- Drag boxes where you like; they stay there, saved in the .blend. **Tidy Up** puts all of them back in columns.
- X or Delete takes the selected boxes out, with the choices that lead to them. Their animations stay in the file.
- After a choice: **Space** means the Space key takes it in game, **needs treat** what the player must have, **after the loop** that the loop finishes first.

**Poses that meet.** A move begins on the first frame of the idle it leaves and ends on the first frame of the idle it reaches, for every actor. A piece you have not animated (its box says so) follows by itself. One you have animated is never changed: if an idle moves away from it, its box says which bone is off and by how much, with a red **Fix Its Ends** button. That keys its ends to meet; the keys between stay. **Check Poses** looks at all of them.

**A choice's settings** (click it): its words, **On Space** (the Advance key takes it; one per idle), **Finish the loop first** (else it moves on at once), **Needs** (greyed until the mod says so, e.g. `treat` or `treats>=1`), and taking it out. Pieces only it led to leave the tree; their animations stay in the file.

**Play Interaction** runs it in the viewport. The box playing has a green frame and its choices are the buttons (they are in SF Model too), blending over 0.4 seconds as OSF does. **From Here** starts at the piece you are on. Untick **Needs Met** to see the greyed choices. Stop Playing puts everything back.

**Save/Export Interaction** (SF Export, or the Scene Builder) writes every piece for every actor, puts the clips in the scene, saves the .blend and writes the scene to the pack picked in the Scene Builder. Roles come from the actors; tags are set in the Scene Builder. It is not written while a move leads nowhere; it warns about a piece nothing leads to, an idle with no way out, and pieces that do not meet. Clips are written without Pivot at Contact Point, so the actors stay lined up from piece to piece. Props are not written into an interaction yet.

**Load Scene** opens branching scenes made by hand too (FF's lay down) and writes them back unchanged if you change nothing.

**In game:** the scene is a normal OSF scene and Space takes the On Space choice. On-screen keys for the others, greyed needs and Finish the loop first wait for SIF. They are kept in the pack as tags: `sif.choice.<piece>.<choice>.needs.<fact>` and `.finish_loop`.

**Export speed.** Until 2.5.122 each clip also baked every other animation in the file, then dropped them. Now only its own is baked; the clips are the same and a file with many animations exports several times faster.

### The Target: which actor the tools work on

New Animation, the IK, the pose tools, the cues and the export all work on one actor: the **Target**. The same Target field is on SF Model (Model to Work On), SF Cues, SF Export and in the Poses and Attach windows. Change it on any tab and every tab follows. Each actor is listed with what it is, e.g. "Root (Grub)", "Root.001 (Heatleech)", "VCOFemale (VCO Female 3.1.3)". The IK box names the actor it works on, e.g. "IK Body Curve: Root.001 (Heatleech)". Models imported before 2.5.29 show their race instead (LarvaA, ParasiteA).

### IK Legs and Arms (pose by pulling)

**Add IK Legs and Arms** (under New Animation) lets you pose a VCO body by pulling instead of turning every bone. It adds orange handles: one at each foot and hand, one in front of each knee and one behind each elbow, and picks **COM** (the hips) for you.

- Grab COM (G) and move it down: the knees bend and the feet stay where they are. R turns the body.
- Grab a foot or hand handle: the leg or arm follows, and the foot or hand turns with the handle. The hand handles ride with COM, so the hands come along when the body moves; the foot handles stay on the floor.
- Move a knee or elbow handle to choose which way the joint points. It moves along when you move its foot or hand handle, so a plain move does not flip the bend.
- **Turn the wrist** (the arm stays still):
  1. Click the orange handle at the hand: SSF_IK_L_Hand or SSF_IK_R_Hand.
  2. Press R and move the mouse, or use the Rotate tool's rings. R then X, Y or Z turns about one axis; type a number for degrees.
  3. Click to drop, then press I and pick Rotation (or Location & Rotation) to key it.
  The hand turns at the wrist. The shoulder, upper arm, elbow and forearm do not move. When the hand twists (turns about the forearm), the forearm's three twist bones turn with it, so the skin twists along the forearm instead of pinching at the wrist. Only the twist goes to them, not the hand's bend. Elbow to wrist they take 28%, 46% and 84% of the hand's twist: the shares the game itself uses, measured on its own captured poses. The exported clip has the same turns.
- **Turn the foot** the same way with SSF_IK_L_Foot or SSF_IK_R_Foot: the foot turns at the ankle, and the hip, thigh, knee and calf do not move. The VCO calf has no twist bone, so nothing else turns.
- **The thigh twist bones (2.5.40).** When the thigh turns about its length (the knees out in a cross-legged sit), its two twist bones turn back as the game turns them: L/R_Thigh_Twist (at the hip) by 90% and L/R_Thigh_Twist1 (mid thigh) by 50% of the thigh's turn. These are the game's own shares, measured on its captured poses. Before 2.5.40 they turned with the whole thigh, so the skin wrung and tore at the hip. The exported clip has the same turns.
- **The upper arm twist bones (2.5.66).** When the arm turns about its length, its two twist bones turn back, as in the game: L/R_Biceps_Twist (at the shoulder, with the deltoid) by 73% and L/R_Biceps_Twist1 by 46% of the arm's twist. Before 2.5.66 they turned with the whole arm, so a forward reach caved the shoulder in. The shares match the game's captured poses within 2.4 degrees; the game's own sum jumps when the arm is raised or crosses the chest, so it is not copied exactly. The collarbone (L/R_Clavicle) is still yours to turn. The exported clip has the same turns.
- Key the handles and COM like any bone (select them, I, Location & Rotation).

Nothing moves when you add it. The handles are keyed on every frame that has a key, and on the current frame too if you posed it without a key. Each keyed frame then looks exactly as before. Between keys the limbs follow the handles, so in-betweens can differ from the old ones; the message gives the largest difference.

**Files made with earlier versions.** In 2.5.21 the knee and elbow handles hung from the foot and hand handles, so turning a hand handle swung the elbow and moved the whole arm. Before 2.5.24 the forearm twist bones did not follow the hand. Opening such a file updates the IK by itself:
- every keyed pose stays as it was, in every animation of the file that keys them;
- the IK box then says "IK updated (...), keyed poses kept";
- between keys, a hand that was keyed twisted can look a little different, because the twist bones and elbow handles now follow the hand the new way;
- save the file to keep the update.
Remove, then Add, works too.

**Files with IK from before 2.5.66** get the upper arm twist bones when opened, the same way as the thighs below: only the shoulder and upper arm skin changes, any turn keyed on those two bones is replaced, and the IK box says so. Save to keep it.

**Files with IK from before 2.5.40** get the thigh twist bones when opened. This is the fix, so it changes their look: on every keyed frame they take the game's share of the thigh's turn and none of their own, so a sit that tore at the hip shows right. Nothing else moves. The IK box says "The thigh twist bones now turn with the thigh as in the game"; save to keep it. With the IK off (never added, or removed) the rig has no constraint of ours: the twist bones show their own keys, as before.

**Remove IK Legs and Arms** takes everything off. The legs and arms are keyed as plain bone turns on every keyed frame, so those frames look as they did; the message gives the largest in-between difference. No handle, helper bone or constraint is left.

**Export OSF Clip** works with the handles on. For the export only, it plays a copy of your action with the pose the viewport shows written as plain keys on every frame. The handles and helper bones never reach the clip, and your action, handles and constraints are put back as they were. The test proves the clip's bones match the viewport to 0.002 mm. If the export or the clip check fails, everything is put back, including the handle keys the export added to an animation that had none (2.5.50); each step of putting back runs even if another fails. The animation put back keeps its shield (fake user), and the half-written clip is removed and the one from before put back even if putting the animation back fails (2.5.51).

Order: Switch Rig to VCO, Load Game Pose, takes and New Animation (from the rest or a game pose) come first. With the handles on, those tools refuse and say to remove the handles first. New Animation from the current pose works with them on. An SFF Body template rig has no COM bone; it is refused with the way round it (Switch Rig to VCO).

Why Blender's own Auto IK fails on this rig: no game bone is connected to its parent, and the leg bones' tails do not point down the leg (R_Thigh is 3.4 cm long and points sideways). Blender's IK lays a chain head to tail, so it puts the foot on the calf's sideways tail. The handles bend a hidden, properly shaped helper chain instead, and the game bones copy it.

#### Every animation keeps its IK (2.5.28)

IK works for every animation of the rig in the file, not only the one on the rig when you click Add. Add IK Legs and Arms (or Add IK Body Curve) keys the handles in each of them, from that animation's own poses, so each keyed frame looks as before. Leave the IK on and switch between Start, Loop and End freely. Play Set, Save/Export Set and Export OSF Clip each show and write every animation the way the 3D view shows it with the IK on, in-betweens included.

On a recorded take with a key on every frame, Add can take about a minute.

- **An animation that came in without handle keys** (from another file, say). The IK box says so and offers **Key the IK Handles**. Play Set plays it from its own keys and says so. Save/Export Set and Export OSF Clip key its handles from its keys before writing it, and the message says so.
- **New Animation with the IK on** keys the handles on frame 1.
- **Opening a file** with the IK on keys the handles in any of its animations that lack them. The line in the IK box says which.
- **Remove IK** puts plain keys on each animation's keyed frames, as before. Between keys the limbs then turn from key to key again; the message gives how far they move. To keep the in-between look, tick **Keep the in-between look** before Remove: the legs and arms are then keyed on every frame of each animation.

#### Scaling bones with the IK on (2.5.31)

With IK Body Curve or IK Legs and Arms on, scale works as it does with the IK off:
- **A bone:** pick a body bone (or her thigh, calf, upper arm or forearm), press **S**, and key it with **I** (Scale, or Location, Rotation & Scale). Its children follow, and the curve or the IK still places and turns it. Up to 2.5.30, S on these bones did nothing while the IK was on.
- **A handle (creatures):** S on **Head**, **Tail** or a tail **Tip** tapers that half, from 1 where the half starts to the handle's scale at its end. S on a **Mid** scales its whole half evenly. S on **Body** scales the whole creature. Key the handle as usual.
- **Size of the whole actor:** still **Set Size**. It works with the curve on and keeps the handle keys.
- **Keys, Remove and Export:** keying only a scale on a frame keys the handles there too. Remove (keyed frames or every frame) keeps the scale the view showed. Export OSF Clip writes it.
- **Older files:** opening a file whose IK was added before 2.5.31 sets this up. Nothing moves.

#### Your IK pose is always keyed (2.5.30)

With the IK on, the pose you see lives in the handles. 2.5.30 makes sure the handles get keys:
- When the body gets a key on a frame (I with the body bones picked, or auto-keying), the handles are keyed on that frame too, as they stand.
- If any keyed frame of the animation on the rig has a handle without a key, the IK box says **"IK handles are not keyed: your pose is not saved"** and lists the frames. **Key the IK Handles as Shown** keys them on every keyed frame, as the 3D view shows each one now.
- Remove IK on one rig only takes that rig's handle keys out of that rig's animations. Up to 2.5.29, Remove on one rig, e.g. the grub, deleted every rig's handle keys in the whole file.

#### Terrormorph face fingers (2.5.37)

Add IK Legs and Arms on a Terrormorph (Base, Anomaly and Plated) also puts IK on its seven face fingers:
- **The fingers:** right A, B and C and left A and B on C_Head; left and right D on the jaw. Each has four bones.
- **Tip handles:** each finger tip gets an orange handle. G on a tip handle bends its finger to it, and R turns the tip. The bend handles are hidden to keep the face readable.
- **Face Fingers handle:** **Pick Face Fingers** picks one Face Fingers handle in front of the face. G and R move and turn all seven tip handles, and S spreads or closes them.
- **What carries them:** the head carries all seven; the jaw carries its two (they open with the mouth); the Body handle carries everything.
- The two jaw fingers take the Face Fingers move as the jaw sees it. With the mouth open, their move follows the jaw's angle.
- Keyed with the body, covered by the not-keyed warning, baked into plain keys on export, and taken off by Remove, like the other handles.
- **IK added before 2.5.37:** the IK box shows **Add Face Finger IK**. It keys the finger handles on every keyed frame of every animation of the rig, and nothing moves.

#### Whole-body handle (2.5.36)

Add IK Legs and Arms puts an orange **Body** handle on the ground under the hips. It works on her, the Terrormorph, Quadruped A and C (Sirens), and every rig that gets IK Legs.
- **Pick Body** (next to Pick Hips) picks it. **G** moves the whole actor. **R** turns it in place about the handle.
- Feet, knees, hands, elbows, head and neck handles and the hips all go with it, and nothing stretches. The foot and knee handles hang on Body; COM (on a creature, its root bones C_spine and C_hips) follows Body.
- It is keyed with the body and covered by the not-keyed warning, like the other handles.
- **Export OSF Clip and Remove** bake the move into COM's (the root bones') own keys. The clip's Root node gets no rotation and no scale, and the clip passes check_clips.
- **IK added before 2.5.36:** the IK box shows **Add Body Handle**. It puts Body on at rest and keys it on every keyed frame of every animation of the rig, so nothing moves.
- **Not carried:** her Root-level helper bones (cameras, AnimObjects). Clips never animate them.
- The grub's and Heatleech's IK Body Curve keep their own Body handle, as before.

#### Actor names from the race or species (2.5.35)

Import Model and the VCO import name the actor from what it is:
- **Names:** Xenogrub (the LarvaA Maggot model, which the FF calls the Xenogrub), Heatleech, Terrormorph, Terrormorph Plated, Sirens, HumanFemale (the SFF Body), HumanFemale VCO and HumanMale VCO. Any other template takes its file name (Grub, Bladed Back, ...).
- **The armature:** a template's armature is "<name> Rig". A VCO body is one object, so it has only the one name.
- **A second import of the same kind** gets "Xenogrub 2" instead of ".001".
- **Switch Rig to VCO:** the VCO body takes the actor's name, as before. When that name was only an import's generic "Root", it keeps "HumanFemale VCO" instead.
- **Clips do not change.** Each renamed object remembers the name its import gave (Root, COM, VCOFemale), and Export OSF Clip writes that name, so a clip is byte for byte the same.
- **Files from before** keep their names when opened. SF Model shows **Name from Race: Xenogrub** under the Target while the Target still has an import's generic name. One click renames it and its armature, and the Target follows. Imports older than the model stamp are recognised by their mesh names (LarvaA_Maggot:0).

#### Physics, helper and face bones in clips (2.5.34)

A clip never contains VCO's `TF_*` physics bones, whatever is keyed in the file, so the game's physics moves the breasts, butt and belly. Since 2.5.35 the bones have no node in the file at all. OSF builds a clip's skeleton from every node in the file, keyed or not, and holds an unkeyed node at its rest pose every frame (OSF 1.4.0 GLTFImport.cpp and Graph.cpp). So 2.5.34's clips, which kept the nodes but not the keys, still pinned the physics. The four VCO twist helpers (`L/R_HipHalf`, `L/R_ShoulderHalf`) are left out the same way. The FF pack's working clips have none of these nodes, and every other node of ours they have too. Scene Forge 2.5.33 and earlier keyed every bone on frame 1 of New Animation and whenever a saved or game pose was applied. Clips exported from those files held the physics bones still, and the body went stiff in game.

- **Export OSF Clip and Export Set leave out:**
  - every `TF_*` bone;
  - every helper bone (hidden bone layer 4: cameras, weapon and backpack points, tail stubs, AnimObject bones);
  - the `faceBone_*` bones when the face does not move in the animation.

  This matches the FF pack's working clips. A face bone he moves stays in the clip. The export message says how many bones were left out.
- **New Animation and Apply Pose** no longer key physics or helper bones.
- **Animate Physics Bones** (on the Export tab, off by default) writes the `TF_*` keys on purpose. The clip then holds them still in game.
- **check_clips** fails a clip that has any `TF_*` node, keyed or not.
- **Files from before 2.5.34** are fixed by exporting again. No re-animating is needed: the body bones' keys come out the same.

#### Head and neck (2.5.33)

Add IK Legs and Arms also puts two orange handles on the head and neck: **Head** sits on the head and **Neck** in front of the neck. Both ride on the chest, so bending the spine or moving COM carries the head along.
- **G on Head** moves the head. The neck bones (C_Neck and C_Neck1) bend together to follow, and C_Neck_Twist rides on C_Neck.
- **R on Head** turns only the head.
- **G on Neck** chooses which way the neck bends.
- **IK added before 2.5.33:** the IK box shows **Add Head and Neck IK**. It adds the two handles and keys them on every keyed frame of every animation of the rig, from that frame's own neck and head. Nothing moves, and the leg and arm handle keys are not touched.
- The Terrormorph (C_Neck1 to C_Neck3, then C_Head) and Quadruped A and C (C_Neck1 and C_Neck2, then C_Head1) get the same two handles. The tail has its own handle since 2.5.79, the jaw and tongue since 2.5.120.

### IK Legs on the Terrormorph and Quadruped A (2.5.32)

**Add IK Legs and Arms** works on these creatures too. Every leg gets an orange foot handle and a knee handle, and every handle stays where it is when the body moves, so all the feet stay planted.
- **Terrormorph** (Base, Anomaly, Plated): the hind legs (Foot, Knee), the arms (Hand, Elbow) and the two big spider legs (SpiderFoot, SpiderKnee). A spider leg bends three bones, and its knee handle sits on its middle joint (the top of the arc).
- **Quadruped A** (every model, e.g. the Ankylosaurus) and **Quadruped C** (the same leg bones): the front legs (FrontFoot, FrontKnee) and the back legs (BackFoot, BackKnee). The foot handle sits on the ankle, and the toes ride on it.
- **Pick Hips** picks C_hips and C_spine (the hips and the chest): G moves the body over the planted feet. C_hips alone moves the rear; C_spine alone moves the front.
- R on a foot handle turns only that foot. The neck (2.5.33) and the tail (2.5.79) have their own handles, and since 2.5.120 the jaw and tongue.
- Everything else is as on VCO: the handles are keyed with the body, Remove only touches that rig, the clip export bakes plain keys, and the "not keyed" warning and Key the IK Handles as Shown work the same.

### IK Body Curve: the Xenogrub and the Heatleech

On a Xenogrub (any of the 16 LarvaA models) or the Heatleech, the same button reads **Add IK Body Curve**. The body then bends along a smooth curve that you shape with orange handles:

- **SSF_IK_Body**, in the middle. G moves the whole creature, R turns it. Add picks it for you.
- **SSF_IK_Head**, at the head: pulls the front half round. R on it turns only the head.
- **SSF_IK_Tail**, at the tail end: pulls the back half. R on it turns only the last tail bone; on the Heatleech the tail tips swing with it.
- **SSF_IK_Head_Mid** and **SSF_IK_Tail_Mid**, half way along each half: they shape the bend (pull one out to the side for a rounder curve).
- Heatleech only: **SSF_IK_L_Tip** and **SSF_IK_R_Tip**, with **SSF_IK_L_Tip_Mid** and **SSF_IK_R_Tip_Mid**: each tail tip has its own curve, which stays on the tail.

The body keeps its length. Pull the Head handle further than the body reaches and the head stops at the body's end, along the curve, like an arm that cannot reach. Push it in and the body bunches into the curve; no bone gets longer or shorter.

**Curl the grub** (into a C, seen from above):
1. Set the Target to the grub. On SF Model, click **Add IK Body Curve**. The grub is in Pose mode with Body picked.
2. Press 7 on the number pad for the top view.
3. Click **SSF_IK_Head** (the orange handle at the head). Press G and move the mouse round to one side and back towards the tail; click to drop. The front half bends round.
4. For a tighter curl, click **SSF_IK_Head_Mid**, press G and move it out the same way.
5. To bring the tail round too, do the same with **SSF_IK_Tail** and **SSF_IK_Tail_Mid** towards the head.
6. Face the head along the curl: click SSF_IK_Head, press R and turn it.
7. Key it: select the handles you moved (Shift-click), press I and pick Location & Rotation.

**Lift the Heatleech's head and tail:**
1. Set the Target to the Heatleech and click **Add IK Body Curve**.
2. Press 3 on the number pad for the side view.
3. Click **SSF_IK_Head**, press G then Z and move the mouse up; click to drop. The head rises, and the front half curves up from the middle.
4. Click **SSF_IK_Tail**, press G then Z and move it up the same way. The tail and both tail tips rise; the middle stays down.
5. Tilt the head: R on SSF_IK_Head. Point a tail tip: G on SSF_IK_L_Tip or SSF_IK_R_Tip.
6. Key the handles you moved: select them, press I, Location & Rotation.

The rest works as with IK Legs and Arms:
- adding moves nothing on keyed frames;
- **Amber Crawler, Symmetrical and Macaroni (2.5.66):** on these three the bone C_Head is only the lower jaw, and the skull hangs on a bone behind it. The Head handle holds the skull's bone, so it turns the whole head and the jaw rides along; to open the mouth, turn C_Head itself. Before 2.5.66 the handle turned only the jaw and the mouth tore. In a file that already has the curve, the IK box says so: click Remove, then Add; the keyed poses stay.
- **Remove IK Body Curve** keys the pose as plain bone turns and takes the handles, helper bones and curves away;
- Export OSF Clip writes the pose the viewport shows (the test proves 0.002 mm), never the handles or curves;
- Save Pose and the pose list work with it on (a picked handle counts as its half of the body, Body as all of it).

The curve objects (`SSF_IK_curve_<rig>_Head` and the others) are hidden in the outliner and are not part of the actor; leave them alone. 

### IK on every creature (2.5.77)

Every creature model in the tool takes IK. Set the Target and click the button in **Pose with Handles (IK)**; the tool picks the right kind.

**Creatures with legs** get **Add IK Legs and Arms**. Pick Hips and G: the body moves, the feet stay.

| Creature | Legs | Also, on models that have them |
| --- | --- | --- |
| BipedA | 2 legs | front arms, rear arms, head and neck |
| QuadrupedA, QuadrupedC | 4 legs | head and neck |
| QuadrupedB | 4 legs | head and the long neck |
| HexapodA | 6 legs | the two big arms |
| HopperA | 6 legs | |
| MantidA | 4 legs | arms, front and back belly arms, head and neck |
| OctopedeA | 8 legs (Foot1 to Foot4 on each side, front to back) | arms |
| FlyerA | wings | legs, head and neck |
| Critter | 8 small legs | up to 6 more |
| Terrormorph | 6 legs and arms | head and neck, face fingers |

- **Arms and wings go with the body**, as a person's hands do. Feet stay where they are.
- **Foot on the ground:** the last leg bone of a Hexapod, Hopper, Mantid, Octopede or Critter runs from the last joint to the ground, with no foot bone. The handle sits on the real foot tip, measured from the skin. R on such a handle does nothing: the leg's angle comes from the knee handle.
- **A Critter's legs of one bone** have no knee, so they turn towards their handle and cannot stretch to it. Move the body far and the foot leaves its spot.
- Spider mouth parts, mandibles, toes and fingers are turned directly, as before. Jaws and tongues have handles since 2.5.120 (below).

**Tails, small wings, antennae and the rest (2.5.79).** The tool looks at each model's own bones, so two species of one family can get different handles. Every one of these with two bones or more gets a handle at its tip and, where there is something to shape, a **Bend** handle:

| Part | Handle | On |
| --- | --- | --- |
| Tail | `SSF_IK_C_Tail` | every creature with legs that has one |
| Tail tips | `SSF_IK_L_SideTail`, `_R_` | the Bipeds with a split tail |
| Small wings | `SSF_IK_L_Wing`, `_R_` | Hoppers and Mantids |
| Back fins | `SSF_IK_C_BackFinB` and on | QuadrupedC |
| Antennae | `SSF_IK_L_Antenna`, `_R_` | Critter, Hopper, Mantid, Octopede |
| Chin tentacles, long ears | `SSF_IK_L_ChinTentacle`, `SSF_IK_L_Ear` | QuadrupedB |
| Loose strands | `SSF_IK_C_Strand...` | models with cloth bones |
| Jaw | `SSF_IK_C_Jaw` (body curve: `SSF_IK_Jaw`) | every creature whose jaw bone holds skin |
| Side jaws | `SSF_IK_L_Jaw`, `_R_` | Hoppers, Terrormorph |
| Tongue | `SSF_IK_C_Tongue` | the QuadrupedA models that have one |

- G on the tip handle bends the part; the Bend handle picks the side it bends to. They all go with the body.
- A part of four bones or more: R on the tip handle turns its last bone. A shorter one ends at the handle and R does nothing.
- A tail that is one long stiff piece (Brainsquid, Brightcage) turns towards its handle and cannot fold up to it.
- **Loose strands** are the game's cloth bones. The game may move them itself, over what a clip says. Not tried in the game yet.
- **Jaws (2.5.120)** are one bone: G on the handle at the tip opens and closes the mouth, the jaw stays on its joint, and there is no Bend handle. The tongue rides on the jaw.
- IK from before 2.5.79 (jaws and tongues: before 2.5.120): the IK box shows an Add button for the new handles. Your poses and keys stay.

**Creatures without legs** get **Add IK Body Curve**:

- **MantaA:** Body, Head and Tail with their Mid handles, and one handle and a Mid handle on every wing (since 2.5.79 also those of two bones).
- **SwimmerA:** the same for the tail and the fins, and since 2.5.79 the upper and lower tail fin (TopTailFin, BotTailFin). The neck is one stiff piece on the Head handle; C_head turns directly. The jaw has a handle at its tip since 2.5.120, on the mantas too.
- **FloaterA:** Body, Head (the top) and Tail (what hangs below). Where the lower body has fewer than three joints, Tail is one stiff piece with no Mid handle. Loose strands (cloth bones) have a handle each since 2.5.79; the game may still move them itself.

A creature without legs whose IK is from before 2.5.79 (its jaw: before 2.5.120) keeps the handles it has. For the new ones click Remove, then Add; the IK box says so.

The test (`tests/blender_ikxeno.py`) runs all 226 models: adding, sizing and removing move nothing on the keyed frames.

### Cues (body events)

Cues are timeline markers. The **Cues** panel (SF Cues tab) places them so nothing is typed:

1. Pick a **Cue**. The list holds every cue SIF reads; hover over one for what it does. One marked **(not live yet)** is agreed but no installed mod reads it. A cue that takes a number shows a **Value** box (a blank one means an equal share). `sif.implant` and `sif.deliver` work in pairs and get two buttons: **Add Start Here** with the share in the box, and **Add Stop (=0) Here** where that share is done; the shares add up to 1, and the panel shows the total. **Other id...** takes any id. **Every Loop** makes the new cue fire on every pass of a looping stage (marker name ending ` @loop`, written `"repeat": "loop"`); without it OSF fires a cue on the first pass only.
2. Go to the frame and click **Add Cue Here** (or the start and stop buttons). The marker is named for the cue (`sif.seed=0.5`). You can also drag markers in the timeline.
3. Each row lists the frame (click to go there), the cue and its `at`; hover over the cue for what it does. Under the rows the panel names a cue SIF would ignore or play wrong. The buttons switch Every Loop on or off for that cue, give it the Value field's value, move it to the current frame, or delete it.
4. **Lead (s)** fires every cue that much earlier on export, never before the clip's first frame.
5. **Export OSF Clip.** With **Write Cues on Export** on, the message lists each cue and its `at`, and the text block "Scene Forge cues" holds the full list with the scene line to paste, e.g. `"cue": [ { "at": 0.5, "id": "sif.seed=0.5" } ]`. A marker outside the clip is named there as not written.

A marker is a cue when its name starts with `sif.` or `cue:` (`cue:` is dropped); other markers are left alone. `at` is the marker's time in the written clip divided by the clip's length, as OSF Animation 1.4.0 fires it; a cue on the last frame is written as 0.9999 because OSF needs `at` below 1. OSF times a stage's cues on the first role's clip, so both roles' clips should be the same length.

### Scene data (the pack's `.osf.json`)

The **Scene Builder** (SF Scene > **Open Scene Builder**, or the Scene tab of any Properties editor) edits one scene of a pack file and writes it back.

1. **Pack File**: the pack's `.osf.json` in your repo. Blank = the FFA pack in the repo. A file in the game folder is refused. The arrow beside it lists the packs used lately (newest first); the folder button opens the file browser.
2. Pick a scene and click **Load**, or **New** for a new one.
3. Edit the **Id**, **Name**, **Shape** (Stage list, or Start, Loop, End) and **Tags**. Hover over any tag for what it does:
   - **Tags on this scene**: click one to take it off.
   - **Size of xeno** (each creature role has a row): **Any**, **Newborn**, **Juvenile**, **Adolescent** or **Adult** replaces that role's size tags with the right ones for its race.
   - **Add a tag**: pick the **Kind**, then the word, or the role (from this scene's roles), fact and number; the tag is shown as it will be written. **Add This Tag** puts it on.
   - **Other tags**: click one to put it on. **Type Tags** still takes any tags, separated by commas.

   The list is SIF's own `docs/pack-vocabulary.json`, read from `D:\Dev\Starfield\mods\sif*` when it is there (the newest one, so a tag added to SIF shows up by itself), else the copy in `templates/`.
   **Check before writing**, at the bottom, names what SIF would ignore or play wrong: a cue or tag it does not know, a tag for a role the scene does not have, a stop with no start, shares that do not add up to 1, and size tags that shut out the size the clips are named for. It never stops the write.
4. **Roles**: the name, the race (Human, Xenogrub, Heatleech, every other creature skeleton by its name in **Bring In a Model** (2.5.78), or Other... for any `Plugin.esm|0xID`, several separated by commas), the **Sex** (Any, Female or Male; 2.5.78) and the **Offset**. A creature race covers every species on that skeleton. **From Export** fills the offset worked out when that role's clip was exported with Pivot at Contact Point.
5. **Stages**: one clip per role, as the pack lists it (`OSF/FFA/clips/x.gltf`). Beside each clip:
   - the **arrow** lists the clips found next to the pack (its `clips` folder, and every folder its scenes already use), only this role's race (clips whose race cannot be told are listed last, marked; **Show All Clips** above the parts lists every race), each by a friendly name and its length: `heatleech_birth_f_1.gltf` reads **Heatleech Birth 1** (the role letters `f`, `m`, `x` and `vco` are dropped, words capitalised; hover for the file name). The race comes from the clip's own bones (matched against the race's template), else from its file name (`_x` with a creature name first is that creature; `_f`, `_m`, `vco` are Human). A Human role's **Clips For** (Any body, Female, Male, VCO) narrows its lists by the file name (`_vco`, `_m`, `_f`; the skeletons are the same, so the bones cannot tell); it is not written to the pack. Male and VCO clips read e.g. **Xenogrub Birth 1 (VCO)**;
   - the **folder button** opens the file browser in the remembered clips folder; the file is stored the way the pack lists it, and a file outside the pack's `OSF` folder is refused;
   - the **export button** fills in the clip you exported last, if it is inside the pack's folder.
   The field shows what is stored and can still be typed in. Under a picked clip: its friendly name, race and length (e.g. `Heatleech Birth 1: Human (female), 31.67 s`), with a warning if its race is not the role's. **Plays**: Once (no key), Times (`"loops": N`), Hold (`"loops": 0`, loops until advanced or stopped) or Timer (`"timer"`: loops for that many seconds); Times and Hold can also stop after a number of seconds, whichever comes first. **Cues**: Keep the pack's, From export (the cue list worked out when the first role's clip was last exported), or None. From export with no list recorded (clips picked, not exported from this .blend) falls back by itself: to the pack's cues when the scene was loaded with some, else to none, and says so under the part ("No cues: these clips were not exported from this file"); it never stops the write. Preview warns about a cue that fires on the first pass only in a looping stage, a blank-value cue that repeats (SIF counts one pass), and a held stage list, which `SIF.Step` cannot move (use a three-part scene).
6. **Preview Scene** shows the scene as it would be written, with any problem or warning, in the text "Scene Forge scene". **Write Scene to Pack** writes it.

#### Start, Loop, End scenes

Set **Shape** to **Start, Loop, End** for a scene with a start, a loop a mod ends, and a finish (squat down, a squat idle, stand up). It has three parts, each with a clip per role and its own cues:

- **Start** plays once, then the loop starts.
- **Loop** holds (loops) until a mod calls `SIF.Step(interaction, "out")`, or the player presses the advance key; then **End** plays.
- **End** plays once and the scene ends.

The tool calls the parts Start, Loop and End; the pack keeps OSF's ids for them, `in`, `loop` and `out`, so scenes written before still load and mods still end the loop with `"out"`. It is written in OSF's graph form: `"entry": "in"` and `"nodes"` with `in`, `loop` (`"loops": 0`) and `out`, the loop's only branch being `out` (id `out`, label `Out`, the default). A stage list cannot be stepped by `SIF.Step`: its stages have no named branch. Cues sit on each part, not on its stage, because OSF refuses cues on a stage inside a part. Tick **Every Loop** on a loop cue that should fire on each pass. A cue with no value counts 0 shares in a three-part scene (SIF counts cues on stage lists only), so give such cues a value. Loading a scene with parts of any other shape is refused, so it is never rewritten by mistake.

Writing changes only that scene's text (or adds it at the end); every other scene, the file's own settings, key order and line endings stay byte for byte. Keys the panel does not show (equip, timers and so on) are kept. A copy of the file before the write is saved beside it as `<file>.bak-<date-time>`; OSF only loads files ending in `.osf.json`, so the copy is never loaded. A file that does not parse, a scene OSF would refuse, or a file in the game folder is not written, and the text says why, one problem per line; with a screen, a popup lists them too. If a stage's clips differ in length the write goes ahead with a warning, because OSF times the cues on the first role's clip.

Put clips in your pack under `Data/OSF/<YourPack>/` and list them in your pack's `.osf.json` scene file (see OSF Animation's documentation).

To check clips already on disk (a pack folder, or single files): `python tools/check_clips.py <folder or .gltf>`. It names each clip that fails and exits with an error, so a pack build stops on it.

---

### Pack Browser: packs by other authors (2.5.73)

**SF Scene > Open Pack Browser** reads a folder of installed OSF packs and makes FF versions of their scenes. The packs are only read, never changed.

1. Pick the **Folder** (the game's `Data\OSF`, one mod, or the mod manager's mods folder) and click **Read Packs**. Pick a **Pack**; **Find** searches ids, names, tags and furniture. Every scene is **Ready** (FF and SIF can use it as it is), **Needs a patch**, or **Can't play yet**, and the picked scene says why.
2. Tick scenes (none ticked: the picked one), set the **FF Word**, the race for roles the pack gives none, and how each stage plays, then **Make FF Version**. Sex per role is worked out from the pack; stages tagged for another cast are left out and reported.
3. On a patched scene: click a role to change its race or sex, add tags from the same lists as the Scene Builder, and per stage set how it plays, leave it out, or add, change and remove cues (part of the clip, frame, start, end or leaving; every loop).
4. Every change is saved at once in **Patches In** (blank: `Documents\Scene Forge Patches`): a folder this window reopens, and `<pack> FF patch.zip`. Install the zip beside the original, which is still needed: the patch holds scene lists only, no animations. If the author updates the pack, scenes that changed are marked; **Start Over** makes that one again.

**Reviewing a pack scene by scene (2.5.75).** Set **Show** to **Not reviewed** and pick the first scene. Check the actors, add tags and cues (the first change makes the FF version), then click **Done, Next Scene**, or **Skip** to leave it out. The marks are kept with the patch, so you can stop and go on later. Each stage shows its length, and a cue can be placed in **Seconds**. **Usual Cue** puts the cue you use most on the last stage of every ticked scene that does not have it yet.

**New Scene from stages (2.5.76).** **Add to New Scene** on any stage collects it in the **New Scene** section. Put the stages in order, give a name and click **Make New Scene**: it joins the list and the patch like any other scene, with its own tags, cues and stage plays. Stages must come from the same pack file, with the same number of actors, the same cast and the same furniture; anything else is refused with the reason. The clips stay in the original pack.

**Pack All Patches** writes the patches of every pack into one `All FF patches.zip`. Install it in place of the single zips. Each original pack is still needed.

The new scenes have their own ids (`ffp.` + the original's), because OSF keeps only the first scene with an id. A patch that would lose any field of the original is refused. The Scene Builder now refuses scenes that use role templates or clip settings, which it would have dropped on writing.

### Rare failures that left something behind (2.5.85)

Five points from the review that only show when something else has already gone wrong.

- **A VCO body that fails to import halfway leaves nothing in your file.** Before, the rig and the meshes read so far stayed, with no stamp.
- **Export names a hidden rig.** A rig that is hidden, or in a collection switched off for the view layer, is named in the message ("unhide it first") instead of a clip being written without it.
- **A refused Write Scene to Pack changes nothing.** The role offsets it works out for the write are put back when the write is refused.
- **A notes file that cannot be read is kept.** `<pack>.sceneforge.json` that is cut short or broken is renamed to `.bad` before a new one is written, instead of being written over.
- **Cache files are written whole or not at all,** so a copy cut short (Blender closed, the disk full) cannot leave a short file that every later import reuses.

### Made ready for other people (2.5.84)

Twelve points from the review that change what a panel says or does, each as Nathan ruled on 12-23.

- **Fertility Framework's own options are out of the way.** The Pack Browser says at the top what it is for and who FF is; "FF Word" is **Used For**, "Can't play yet" is **FF can't play yet**. In a Start, Loop, End scene the two follow-chest ticks sit under a folded **Fertility Framework extras** line, which names the ones that are ticked while it is closed. Hands On reads **Holder** and **Held actor**. The prop list starts with a chair; FF's breast pump is last.
- **No pack and no creature by default.** A blank Pack File means no pack (your last pack is still filled in when a file opens, and the arrow beside the field lists recent ones). Add Role makes a Human named `human`, `human2`; picking a creature race renames a role that still has that name to `xeno`, `xeno2`. A name you typed, or one read from a pack, is never changed.
- **A Set name that the naming rule would misread is refused**, with the reason under the field: `week_end` (the rule reads `end` as a part), `x_ray` (`x` is an actor), `hug_2` (the number has its own field). New Animation says the same instead of shortening the name silently.
- **The Target list holds only actors**: an object that is a rig or has one under it. The Cube, the Light and the Camera are gone from it.
- **Export never writes somewhere you cannot see.** With Export Path blank, the folder the clips go to is shown under the field. Export OSF Clip and Save/Export Set ask before replacing a clip that this file did not write (asked once for clips written before 2.5.84).
- **Load Scene and New Scene ask** when the scene in the panel has changes not yet written to the pack.
- **Switch Rig to VCO works on the Target**, says why when it is greyed out (hover it), and asks you to save first, since the way back from a failed switch is File > Revert.
- **Re-trim, Find Loop and Whole keep your hand edits.** A take you changed by hand since it was loaded keeps its name and its keys; the new cut is a new animation named `<take>_cut`.
- **Add IK has an Only this animation tick box.** Off (as before), the handles are keyed in every animation of the rig in the file. On, only in the one shown; use Key the Handles in This Animation when you go to another.
- **A long report is not cut short.** When it does not fit the status line, the whole of it is in the text **Scene Forge report** (Text Editor), one point per line.
- **The Cues tab says where the other cues are**: "2 cues are on Xenogrub: make it the Target to see them".

### Finding your folders on any PC (2.5.83)

- **The game is found wherever it is installed:** every Steam library (read from Steam's own list) and a Game Pass install on any drive, not only `C:\Program Files (x86)\Steam`. If it is still not found, set **Game Data Folder** in the add-on preferences. Mod Organizer 2 users point it at the real game folder's `Data`.
- **Documents is the folder Windows uses,** also when OneDrive has moved it (new packs, patches).
- **A pack is never written into a mod manager's folder,** as it never was into the game's: Write Scene to Pack now refuses Vortex's folders as New Pack and Zip Pack did.
- **Export leaves your mode and selection as they were** (Pose mode on your rig, your selected objects).

### Fixes from the review before release (2.5.82)

Found by reading every panel and checked in Blender before changing anything.

- **Cues stay with an animation you rename by hand.** Renaming an animation in the Action Editor used to drop its cue markers at the next redraw.
- **An animation is not lost when another replaces it.** Bringing in a pack clip, Copy From File and the Start, Loop, End buttons now keep the animation they switch away from, even one keyed by hand outside any set.
- **The Target stays the actor you picked.** Deleting, adding or renaming another object could silently make a different actor the Target (Blender keeps a list choice by its place in the list). Import Model now also makes the new model the Target, as the VCO import did.
- **Zip Pack leaves your notes out.** The tool's own `<pack>.sceneforge.json` holds the paths of your .blend files; it and kept last exports no longer go in the zip. The pack's `.morphfollow.json` still does.
- **Clip objects use OSF's key.** A clip written with settings (an offset on one stage) is written as `{"file": ...}`, which is what OSF reads. The panel wrote `path`. Packs written before are still read.
- **A pack clip brought onto a body that has IK** gets its handle keys at once, so the view shows the clip.
- **Poses and sequences named in other alphabets** each get their own file (every such name shared one file before). Names in plain letters keep their files.
- **Copies of a pack's clip are your own.** A size set or saved sequence made from a brought-in clip exports like any other animation.
- **Locked and read-only files give a message, not an error box:** Write Scene to Pack, Export OSF Clip, deleting a pose or sequence.
- **One odd scene no longer stops a whole folder of packs from being read.** Pick Pack takes only a `.osf.json` file.
- **Save/Export Set no longer needs a folder on the author's machine.** With no Source Folder set, the set's .blend is kept beside the open file.
- Smaller: the + beside Number says what it did; an Id left ending in a dot is refused with the reason; Open Source no longer touches the next file you open if its own file fails to open.

### Bring a pack's animation into Blender (2.5.80)

Every stage in the Pack Browser has **Bring into Blender**. It puts a body with its rig in the open file for each role of the stage, with that role's animation from the pack on it, so you can pose a new actor against it. The pack is only read.

1. Pick a scene, then click **Bring into Blender** on the stage you want. For each role choose the body: a new VCO body, the bundled SFF body, a creature model that has the clip's bones, a body already in the file, or leave the role out.
2. The animation is named after the clip file and starts on frame 1. A file with no animation yet takes the clip's frame rate (24 for our own clips), so the keys sit on whole frames. A new body stands where the pack's offset for that role or clip puts it.
3. Bring in another stage of the same scene and it goes onto the same actors, as one more animation each. A stage brought in twice makes nothing new.
4. Import your own actor on SF Model, make its animation with **New Animation** and export it as usual.
5. In the Scene Builder, the clip dropdown of a role lists the pack clips brought into this file, by the path the pack lists them. Your scene names the original file: nothing is copied, and the original pack must be installed for the scene to play.

**Over an animation you have, on an actor you have (2.5.124).** An actor in the file that fits a role is now offered before a new body. Under it, pick **As a new animation** (the pack's own clip beside yours, as before) or **Over** one of that actor's animations. Over an animation:

- Nothing is added to the file: no model, no mesh, no animation. The clip's keys replace the ones there. The animation keeps its name, its place in a set or interaction, and its cues. Ctrl+Z brings the old keys back.
- It is your own animation, so it is exported under its own name, in your pack. Ask the author before you share a pack with another author's animation in it.
- The first actor stays where you have it. The others line up with it as the pack has them, in the keys; no actor is moved.
- In a file with an interaction, **Put It On** picks a piece for every role at once.
- With IK on, the handles are keyed too.

A creature clip that leaves the main body bone (COM) still now shows it at rest, also when you switch to it from a clip that moves it.

**Export never writes a pack's own clip again.** SF Export says so when the Target carries one, and Save/Export Set reports it and writes the other actors. To change such an animation and export it under your own Set name, click **Make It My Own Animation** first.

**The pack's role settings come along (2.5.81).** A role of your scene that plays a brought-in clip takes the settings the pack's own role has (the body parts it equips, the bones it keeps), so the clip plays as it does in the original. A setting your role already has keeps your value. Preview and Write Scene to Pack say which role took what. Stages brought in with 2.5.80 pick the settings up when you bring them in again.

**IK on a brought-in animation (2.5.81).** A pack's clip has a key on every frame, and Add IK keys the handles on each of them. That pass no longer deforms the body's skin while it runs (about ten times faster), and the pointer counts up on long clips. A 20 second clip still takes around half a minute.

What is not carried: clips that are game animations (`.af`) or not installed as loose files are left out with the reason. Bones the chosen body does not have are named in the report and skipped.

### Your own models, and no human body in the add-on (2.5.86)

The add-on no longer carries a human body. The `SFF Body` file that used to sit in `templates/Human/Female` is another author's work and has been taken out. Human bodies come from your own machine:

- **VCO:** pick Race `Human`, a Variant and a VCO model, then **Import Model**. This reads your own VCO install, as before.
- **A model of your own** (an SFF Body you exported, or any body or creature on the game's skeleton, as a `.gltf` or `.glb`): pick the Race and Variant it belongs under, click **Add Your Own Model...** and choose the file. It is copied, with the `.bin` it names, to `%LOCALAPPDATA%\StellarSceneForge\templates\<Race>\<Variant>` and is in the **Model** list from then on. Updating the add-on does not remove it. Nothing is written into the add-on's own folder.

What changed with it:

- `Human` is always in the **Race** list, with `Female` and `Male`, whether or not a model of your own is there.
- The Pack Browser's **Bring Into Blender** offers "New SFF Body (your own copy)" only when you have added a file named `SFF Body.gltf` under Human, Female.
- Telling a human clip from a creature clip uses a list of bone names (`templates/Human/bone-names.json`), not a body file.
- A `.gltf` that needs a file which is not next to it, or that names a file outside its own folder, is refused with the file's name, and nothing is copied. So is a file named like one of the add-on's own models under that Race (rename yours first). Adding a file of the same name again replaces your earlier copy and says so.
- For tests and tools, the folder can be set with the environment variable `SSF_USER_TEMPLATES`. The tests that use an SFF Body need your own copy there.

Tested without the game: `tests/blender_ownmodel.py` (17 checks). Not tested: a `.glb`, and a model with pictures next to it.

### Xeno Parts: put a cover and a part on a creature (2.5.87)

On **SF Model**, the **Xeno Parts** section (folded shut until you open it) puts a cover and a part from the add-on's own library on the creature you are working on.

1. Pick the creature as the model to work on.
2. At the top, pick what you are placing: **Cover and Part** or **Y Mound**. A model carries one at a time. For Cover and Part, choose a **Cover** (Slit Sheath, Permanent Sheath, Belly Mound, Flap Dome), a **Part** (Bulb, Ringed, Ringed with Ridges, Tentacle, Plated, Forked) and a **Colour**. The Y Mound has no part and is never in the Cover list.
3. Click **Add to Model**. The pieces ride the creature's hip bone and follow it when you pose or size the creature. Each piece has its own bones.
4. **Stowed / Out** shows the cover shut with the part hidden, or the cover open with the part out. Under the Belly Mound and Flap Dome the part comes down out of the opening and bends to the front. It poses the pieces; it keys nothing.
5. Under **Move, Turn, Size**, click **Both**, **Cover** or **Part** to pick what to move, then use G, R and S as on any object.
6. **Fit Edge to Body** makes the cover's edge follow the creature's skin, so a cover shaped for one body sits flush on another. It follows the cover as you move it. Click it again to stop. It is optional: off, the cover keeps its own shape. Each saved placement remembers whether it was on. Each point near the edge moves in or out by how much the skin under it differs from the body the cover was shaped on, smoothed across the cover, so nothing dents or tears.
7. **Save** keeps what is on the model as this species' choice, and where it sits. Every species keeps two: its cover with a part, and its Y mound. Saving again replaces that one. **Load Saved** brings the species' saved cover and part back where they were saved.

Changing a chooser and clicking **Swap to These** changes the piece and keeps where you have it. Switching between Cover and Part and Y Mound takes the other off the model and goes to that one's saved place. **Remove from Model** takes the pieces off; saved placements stay.

Where things are kept:

- The library is in the add-on, `xenoparts/`: one `.blend` per piece with small preview pictures inside, and `library.json` naming them. The Siren's placement that passed in game comes with it (`xenoparts/placements.json`), so a Siren gets its pieces in the proven place.
- Your placements are in `%LOCALAPPDATA%\StellarSceneForge\xeno_placements.json`, outside the add-on, so an update keeps them. Each record holds the species, the cover, the part, the hip bone, the pair's place on that bone, each piece's place in the pair, the colour, and the same numbers as position, rotation and size to read. With the fit on, the cover's fitted shape is saved beside it in `xeno_fits/`.
- The **Bring in a model** lists say what is placed: each creature shows `(not placed)`, `(placed: cover only)`, `(placed: Y only)` or `(placed: cover and Y)` after its name, from your own saved placements, and each race shows how many of its creatures have both.
- Size has sliders under Move, Turn, Size: **Size, Both** sizes the cover and part together, **Cover Only** and **Part Only** size one on top of that (the Y Mound has one **Size** slider). Drag, or double click to type a number. They are saved with the placement, and S in the view still works.
- Every species comes with two starting spots nobody has looked at. They are moved toward where placements get saved by `tools/xeno_learn_starts.py`: the cover and part under the hips, a little toward the tail and tilted, and the Y mound beside it, turned round. Move them from there and save. Creatures with no hip bone ride another bone: the manta family rides `C_tail4`, the Heatleech rides `C_body4` (starting half way to `C_body5`). Swimmers have no bone chosen yet. A cover's inner layer (the flesh in the Flap Dome and Y Mound) moves with its outer layer when the fit is on.

What it does not do yet: the clip export leaves these pieces out, so a clip made here moves the creature only. The colour is a preview: it turns the part and a cover's inner flesh, not a sheath's soft skin, which is baked into its hide picture. The hide shown is the Alpha Siren's on every species. The kit tools do not read the placements file yet.

Rebuilding the library from the working files: `tools/xenolib_build.py` and `tools/xeno_siren_place.py` (see each file's header).

Tested without the game: `tests/blender_xenoparts.py` (73 checks), `tests/test_xenoparts.py` (11 tests). Not tested: in a Blender window by hand, and any of it in game.

## Folder structure

* `xenoparts/`: the xeno parts library (see "Xeno Parts" above).
* `templates/`: base `.gltf` models, organised `Race/Variant/model.gltf` (e.g. `templates/LarvaA/Grub.gltf`). No human body is in it; see "Your own models" above.
* `reference/skeleton-dictionaries/`: the old SAF bone dictionaries, kept for reference only; not shipped in the add-on.
* `tests/`: `python -m unittest discover -s tests` (no Blender needed) and `tests/blender_*.py` (headless Blender 3.6, see each file's header).

---

## Notes

* **Blender version:** built and tested on **Blender 3.6**. Newer versions change the glTF exporter and are not supported yet.
* **Animations only:** mesh objects are never exported.
