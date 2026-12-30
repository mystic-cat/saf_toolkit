# Stellar Scene Forge: the guide

New to the tool? Start with [your first scene](02-your-first-scene.md).

Stellar Scene Forge is a Blender 3.6 add-on for making Starfield animations and turning them into scenes the game can play. This guide is for animators and mod makers who know some Blender and have never seen the tool, OSF packs, SIF tags or cues.

Every page starts with what you will have at the end and what you need first. Steps are numbered and use the exact button names. New words are explained where they first come up.

## 1. Install and first look
Not written yet. File: `01-install-and-first-look.md`

- What you need: Blender 3.6. What is only needed for some jobs: Starfield Geometry Bridge and VCO for VCO bodies, the game itself for props, OSF Animation to play a scene.
- Installing the zip, and coming from SAF Toolkit.
- The four tabs: SF Model, SF Cues, SF Scene, SF Export. What the Target is, and the **?** button that shows the help lines.
- The settings to fill in once: your Sources folder, the game's Data folder, the VCO folder.
- [IMAGE: the sidebar with the four tabs]
- [IMAGE: the add-on preferences]

## 2. [Your first scene, from start to finish](02-your-first-scene.md)

This is the main page. You make a short hug between two people and watch it in the game.

1. Make the pack folder and its small starting file. The tool does not make this file for you, so the page gives you the text to copy.
2. Bring in a woman and a man.
3. Make one looping animation for both with **New...**.
4. Pose them with the pulling handles and set the keys.
5. Place one cue.
6. Export both clips.
7. Build the scene in the Scene Builder: two roles, one stage, the tag `sif.word.hug`.
8. Preview it, then write it to the pack.
9. Put the pack in the game.
10. Play it from the OSF Animation Browser, then ask for it through SIF.

It ends with a short "If it does not play" list.

## 3. Models and VCO bodies
Not written yet. File: `03-models-and-bodies.md`

Race, Variant and Model. VCO bodies and **Switch Rig to VCO...**. Creatures. Naming an actor and setting its size.
- [IMAGE: Bring In a Model, filled in]

## 4. Poses
Not written yet. File: `04-poses.md`

Saving and loading your own poses, game poses and takes, finding a loop in a take, sequences.
- [IMAGE: the Poses window]

## 5. Posing with handles (IK)
Not written yet. File: `05-ik.md`

People, every creature with legs, and the body curve on creatures without (grubs, floaters, mantas, swimmers). What happens to your keys when you take the handles off.
- [IMAGE: a person with the handles showing]
- [IMAGE: a Xenogrub with the body curve]

## 6. Clip sets, sizes and the contact point
Not written yet. File: `06-clip-sets.md`

How clips are named, Start, Loop and End parts, saving and exporting a whole set, watching it in Blender, one set for each creature size, and keeping two bodies meeting at the same point.
- [IMAGE: the New... box with its "It Will Make" list]

## 7. Props and attaching
Not written yet. File: `07-props-and-attaching.md`

Bringing in a prop, putting it on a bone, hands that hold, bones that follow or aim. What goes into the clip and what does not.
- [IMAGE: the Attach window]

## 8. Cues
Not written yet. File: `08-cues.md`

What a cue is, adding, moving and repeating one, giving it a value, paired start and stop cues, and a table of the cues SIF knows.
- [IMAGE: SF Cues with two cues in the list]

## 9. Scene Builder and interactions
Not written yet. File: `09-scene-builder.md`

Loading and writing scenes, roles, tags, stages, and Start, Loop, End scenes. What the tool backs up and what it refuses to write.
- [IMAGE: the Scene Builder with the hug scene loaded]

## 10. Pack Browser
Not written yet. File: `10-pack-browser.md`

Reading the packs you have installed, seeing what each scene needs, and making an FF version as a separate patch. This page says plainly that no patch made this way has been played in the game yet.
- [IMAGE: the Pack Browser with one scene picked]

## 11. Checking and fixing problems
Not written yet. File: `11-checking-and-fixing.md`

A list to run through before you share a pack, then problems by what you see: an export is refused, a scene is missing in the game, a body stands in the wrong place, a cue does nothing.

## For each release
Not written yet. File: `REVIEW-EACH-RELEASE.md`

A short list for the author: which button names, defaults, versions and "not tested" lines to check before a new version goes up.
