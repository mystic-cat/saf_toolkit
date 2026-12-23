# Your first scene, from start to finish

At the end of this page you have a short hug between two people, in a pack the game can play. You touch every main part of the tool once. The other pages go deeper.

**What you need**

- Blender 3.6 with Stellar Scene Forge turned on.
- The Starfield Geometry Bridge add-on, turned on.
- Vitruvian Character Overhaul (VCO) and Starfield itself on the same PC. The two bodies come from there.
- To play it: OSF Animation, installed with its Animation Browser.

It helps if you have set a few keyframes in Blender before. You do not need to know anything about OSF or SIF.

**Four words you will meet**

- **Clip:** one animation for one person, saved as a `.gltf` file. A hug needs two clips.
- **Scene:** a small piece of text that says which clips play together, and for whom.
- **Pack:** a folder with clips and one `.osf.json` file that lists the scenes.
- **Cue:** a mark on the timeline. It tells a mod that something happens at that moment.

The bodies in these pictures wear a plain tunic that I added for the guide. Yours come in without clothes. Clothes do not matter here, because a clip holds only movement.

## 1. Make the pack folder

The tool makes the folders and the pack file for you. You do this once for each pack.

1. **Open Blender** and press N with the mouse over the 3D view. The sidebar opens.
2. **Click the SF Scene tab,** then **Open Scene Builder**. It opens in its own window.
3. **Open New Pack** at the top, if it is folded.
4. **Type** `Hug Pack` in Name.
5. **Set Keep In** to a folder you like, but not inside the game's folder. This page uses `C:\Modding`, so make that folder first.
6. **Click Make Pack.** Leave Undress Actors off, so everyone stays dressed.

You now have this, and your clips will be saved in the `clips` folder:

```
C:\Modding\HugPack\OSF\HugPack\hugpack.osf.json
C:\Modding\HugPack\OSF\HugPack\clips
```

## 2. Bring in two people

1. **In the main Blender window,** delete the cube, the camera and the light.
2. **Save the file** as `C:\Modding\HugPack\hug.blend`.
3. **Click the SF Model tab** in the sidebar. If the buttons look cut off, drag the sidebar's left edge to make it wider.
4. **Under Bring In a Model,** pick Race **Human**, Variant **Female** and Model **VCO Female**. Click **Import Model**.
5. **Under Pose with Handles (IK),** click **Add IK Legs and Arms**. Large handles appear at the feet, hands, knees, elbows and head.
6. **Do the same for the man:** Variant **Male**, Model **VCO Male**, **Import Model**, then **Add IK Legs and Arms**.

The **Target** at the top of the tab is the person you are working on. It changes by itself when you bring someone in. You can also change it in the bar above the 3D view.

Both people now stand in the same spot. Move the man:

1. **Check that the Target is HumanMale VCO.**
2. **Click Pick Body.** This picks the handle on the ground that moves the whole person.
3. **With the mouse over the 3D view, type** `G` `Y` `0.29` and press Enter. He moves 29 cm forward.
4. **Type** `R` `Z` `180` and press Enter. He turns to face her.

![The two people facing each other, with the man's Body handle picked](images/02-two-people.png)

Always move a person with **Body**, not in Object Mode. His place is then part of the animation itself, like every other movement.

## 3. Start the animation

1. **Set the Target** to HumanFemale VCO.
2. **Under Animation, click New...**
3. **Pick One clip.**
4. **Type** `hug` in Set, and set Length to `48`. That is two seconds.
5. **Look at It Will Make.** It lists one animation for her and one for him.
6. **Click OK.**

![The New Animation box, set up for the hug](images/02-new-animation.png)

Both people now have an animation, and their standing pose is saved on frame 1.

## 4. Pose the hug

The hug is one pose that breathes a little: a hold, a small squeeze, and back to the hold. The first and last frame are the same, so it can repeat without a jump.

**Frame 1, the hold**

1. **Turn on Auto Keying,** the round dot next to the play buttons. Every handle you move is now saved on the frame you are on.
2. **Go to frame 1.**
3. **Set the Target to her and click Pick Body.** You are now posing her.
4. **Click one of her hand handles.** Press `G` to move it round his back and `R` to turn the palm flat. Do the other hand too.
5. **Move the elbow handles** out and down if an arm bends the wrong way.
6. **Move the head handle** a little to one side.
7. **Set the Target to him, click Pick Body,** and do the same. Put his arms over hers, and his head on the other side.

Look from the front, the side and the back. The numpad keys 1, 3 and 7 are quick for that. It does not have to be perfect.

![The hug on frame 1, with her left hand handle picked](images/02-hug-pose.png)

**Frame 48, the same pose**

1. **Go to frame 48.** Do not move anything.
2. **Set the Target to her and click Pick Body.** With the mouse over the 3D view, press `A` to select everything.
3. **Press** `I` and pick **Location & Rotation**.
4. **Do the same for him.**

**Frame 24, the squeeze**

1. **Go to frame 24.**
2. **Set the Target to her and click Pick Hips (COM).** Press `G` and move the hips about 2 cm towards him and 1 cm down.
3. **Do the same for him,** towards her.

Press Space to watch it. Save the file.

## 5. Add a cue

A mod could play a sound or show a message at the moment they squeeze. The cue gives it that moment.

1. **Set the Target to her.** OSF times cues on the first person's clip, and she will be first.
2. **Go to frame 24** and click the **SF Cues** tab.
3. **Pick sif.contact** in Cue. It means "the two touch".
4. **Click Add Cue Here.**

![The cue in the list, on frame 24](images/02-cue.png)

The list shows `sif.contact at 0.500`, which is halfway through the clip. As it is, the cue fires once, the first time the clip plays. Tick **Every Loop** before you add it if you want it every time.

A cue does nothing on its own. A mod has to listen for it.

## 6. Export both clips

1. **Click the SF Export tab.**
2. **Check that Export Path** is `C:\Modding\HugPack\OSF\HugPack\clips`. Make Pack set it for you.
3. **Set the Target to her.** Under Name you should see "Writes hug_1_f_vco.gltf".
4. **Click Export OSF Clip,** near the bottom of the tab.
5. **Set the Target to him.** The line changes to "Writes hug_1_m_vco.gltf". Click **Export OSF Clip** again.

![SF Export, ready to write the man's clip](images/02-export.png)

The message at the bottom of Blender says where each clip went. Click **Open Folder** to see the two files.

There is also a **Save/Export Set** button, which writes everyone at once. It needs a Sources folder first, so leave it for now.

## 7. Build the scene

1. **Click the SF Scene tab,** then **Open Scene Builder**. It opens in its own window.
2. **Check that Pack File** ends in `hugpack.osf.json`. Make Pack set it for you.
3. **Under This Scene,** finish the Id so it reads `hugpack.hug`, and type `Hug` in Name. The id must be yours alone, so start it with your pack's name.
4. **Under Add a Tag,** type `sif.word.hug` in Or Type Tags and click the **+** next to it. This is how SIF finds your scene when a mod asks for a "hug".

![The top of the Scene Builder with the hug filled in](images/02-scene-builder-top.png)

5. **Under Roles,** there is one role called "human". Change its Name to `her` and its Sex to **Female**.
6. **Click Add Role.** The new role starts as a Xenogrub. Change its Name to `him`, its Race to **Human** and its Sex to **Male**.
7. **Under Stage 1,** click the small arrow next to her clip field and pick the clip that ends in `hug_1_f_vco.gltf`. For him, pick `hug_1_m_vco.gltf`.
8. **Set Plays to Times** and Times to `4`. The hug plays four times, eight seconds in all, and then the scene ends.
9. **Leave Cues on From export.** Your cue shows below it.

![The stage with both clips, and the Write buttons](images/02-scene-builder-stage.png)

## 8. Write it to the pack

1. **Click Preview Scene** if you want to read the text first. It goes into a text called "Scene Forge scene", which you can open in Blender's Text Editor.
2. **Click Write Scene to Pack,** then OK.

You will see two warnings. Both are fine here:

- **"hug is not a word SIF knows"** means that it is not on SIF's own list. A mod can use its own word, and SIF then looks for exactly that word. For words that are on the list, this warning helps you catch a typing mistake.
- **"fires on the first pass only"** is about Every Loop, from step 5.

The tool keeps a copy of the old pack file next to the new one, with the date in its name. You can delete those copies when you are happy with the scene.

## 9. Put it in the game

1. **Click Zip Pack** in the Scene Builder. It checks your clips and makes `C:\Modding\HugPack\Hug Pack.zip`. If a clip is missing or broken, it says which one and makes no zip.
2. **Install the zip** with your mod manager, like any other mod.
3. **Check the result.** This file should now exist in the game's folder:

   ```
   Data\OSF\HugPack\hugpack.osf.json
   ```

When you change something later, change it in `C:\Modding\HugPack`, then click Zip Pack and install again. The tool will not write to a pack inside the game's folder.

## 10. See it play

[TO CHECK IN GAME: this step follows OSF Animation's own guide. This exact pack has not been played yet.]

1. **Start the game** and load a save with a man and a woman close together. You can be one of them.
2. **Open the OSF Animation Browser.** You find it in the Launcher tab of OSF Settings. You can also give it a key there.
3. **Find Hug Pack** and start the hug.

If you change the pack while the game runs, open the console and type `cgf "OSF.ReloadPacks"`. OSF then reads all packs again.

[IMAGE: the hug playing in the game]

**From a mod.** The browser is only for trying things out. A mod asks SIF for the hug like this:

```
Actor[] cast = new Actor[2]
cast[0] = Game.GetPlayer()
cast[1] = akCompanion

SIF_Types:StartOptions opts = new SIF_Types:StartOptions
opts.ModId = "mymod"
opts.Strip = 0

SIF.Start(cast, "hug", None, None, opts)
```

SIF looks for a scene with the tag `sif.word.hug` that fits these two people.

## If it does not play

- **The pack is not in the browser.** Check that the file is at `Data\OSF\HugPack\hugpack.osf.json`. Then look at the Mod Issues tab in OSF Settings, which lists mistakes in pack files. A missing comma is the most common one.
- **The scene is there but will not start.** Check that the two people fit the roles: both human, and one man and one woman as you set in Sex.
- **The two people stand inside each other.** Look at his clip in Blender first. If you moved him in Object Mode, put him back, move him with **Body** as in step 2, and export his clip again.
- **It jumps each time it starts over.** Frame 48 is not the same as frame 1. Do the frame 48 part of step 4 again.
- **"VCO" or "Geometry Bridge" is in the message when you import.** Turn on Starfield Geometry Bridge in Blender's preferences. If VCO is not found, set the VCO Folder in Scene Forge's preferences.
- **Something the tool needs is not found.** Open **Setup** at the bottom of SF Model and click **Check Setup**. It names what is missing and what to do.
