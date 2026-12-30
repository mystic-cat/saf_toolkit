"""How every screen of the add-on looks (2.5.65), and the windows that pop out of the sidebar.

His words (12-18): "The buttons and fields are too difficult to see. You have buttons and fields that
span the entire widget, which make it less clear what things are buttons. Everything is edge to edge
... Headers should have clearer separation. Also, the SF Attach and SF Poses I think should just be
pop out windows that are nested under SF Model."

The rules: a section is a header strip over a body with margins; a button is as wide as its words; a
field has its name beside it and stays short in a wide window; help is grey and wrapped."""

import textwrap

import bpy

MAX_WIDTH = 760          # px at UI scale 1: no page or column of a page is drawn wider
TWO_COLUMNS = 1100       # px: from this width a page may use two columns
PAGE_KEY = "ssf_page"    # on the screen of a window this add-on opened: which page it shows
FOLD_KEY = "ssf_fold_"   # on the scene: 1 closed, 0 open
PAGES = {"BUILDER": "Scene Builder", "POSES": "Poses", "ATTACH": "Attach", "BROWSER": "Pack Browser"}


def ui_scale(context):
    try:
        return context.preferences.system.ui_scale or 1.0
    except AttributeError:
        return 1.0


def width(context):
    """The panel's width in px at UI scale 1 (0 when there is none to draw in)."""
    region = getattr(context, "region", None)
    return getattr(region, "width", 0) / ui_scale(context) if region is not None else 0


# ---------------------------------------------------------------------------------------------
# Pieces
# ---------------------------------------------------------------------------------------------

def margins(layout, side=0.6):
    """A column with an empty strip on each side."""
    row = layout.row()
    row.separator(factor=side)
    col = row.column()
    row.separator(factor=side)
    return col


def capped(layout, context, most=MAX_WIDTH):
    """A column no wider than `most`, at the left; the rest of a wide window stays empty."""
    w = width(context)
    if w <= most * 1.05:
        return layout.column()
    split = layout.split(factor=most / w)
    col = split.column()
    split.column()
    return col


def columns(layout, context):
    """(left, right) columns in a wide window, else the same column twice."""
    if width(context) < TWO_COLUMNS:
        col = capped(layout, context)
        return col, col
    row = capped(layout, context, MAX_WIDTH * 2 + 40).row()
    left = row.column()
    row.separator(factor=3)
    return left, row.column()


def is_open(scene, key, closed=False):
    return not scene.get(FOLD_KEY + key, int(closed))


def section(layout, title, icon='NONE', fold="", closed=False):
    """A titled section: a header strip over a body with margins. fold: a key, for one that folds away.
    Returns the body, or None while it is folded."""
    outer = layout.column(align=True)
    head = outer.box().row()
    open_ = True
    if fold:
        open_ = is_open(bpy.context.scene, fold, closed)
        bar = head.row()
        bar.alignment = 'LEFT'
        op = bar.operator("scene_forge.fold", text="", emboss=False,
                          icon='DISCLOSURE_TRI_DOWN' if open_ else 'DISCLOSURE_TRI_RIGHT')
        op.key, op.closed = fold, closed
    head.label(text=title, icon=icon)
    body = None
    if open_:
        inner = outer.box().column()
        inner.separator(factor=0.4)
        body = margins(inner)
        inner.separator(factor=0.4)
    layout.separator(factor=1.5)
    return body


def extras(layout, title, fold, closed=True):
    """A small folding line inside a section (2.5.84: options only one mod uses, out of a stranger's way).
    Returns the body, or None while it is folded."""
    open_ = is_open(bpy.context.scene, fold, closed)
    row = layout.row()
    row.alignment = 'LEFT'
    op = row.operator("scene_forge.fold", text=title, emboss=False,
                      icon='DISCLOSURE_TRI_DOWN' if open_ else 'DISCLOSURE_TRI_RIGHT')
    op.key, op.closed = fold, closed
    return margins(layout, 0.8) if open_ else None


def group(layout, title, icon='NONE'):
    """A smaller heading inside a section, with space above it."""
    layout.separator(factor=0.8)
    layout.label(text=title, icon=icon)
    return margins(layout, 0.8)


def fields(layout):
    """A column whose fields have their names right beside them."""
    col = layout.column()
    col.use_property_split = True
    col.use_property_decorate = False
    return col


def button(layout, idname, text=None, icon='NONE', main=False, **kw):
    """A button as wide as its words. main: the section's main button, taller."""
    row = layout.row()
    row.alignment = 'LEFT'
    if main:
        row.scale_y = 1.35
    if text is not None:
        kw["text"] = text
    return row.operator(idname, icon=icon, **kw)


def buttons(layout, main=False):
    """A row for several buttons, each as wide as its words."""
    row = layout.row()
    row.alignment = 'LEFT'
    if main:
        row.scale_y = 1.35
    return row


def note(layout, context, text, icon='NONE', inset=70, grey=None):
    """Text wrapped to the panel. Help (no icon, or the i) is grey; anything else is at full strength."""
    w = width(context) or 420
    if w >= TWO_COLUMNS:
        w = MAX_WIDTH
    lines = textwrap.wrap(text, max(18, int((min(w, MAX_WIDTH) - inset) / 6.6))) or [""]
    col = layout.column(align=True)
    if grey if grey is not None else icon in ('NONE', 'INFO'):
        col.active = False
    for i, line in enumerate(lines):
        col.label(text=line, icon=icon if i == 0 or icon == 'NONE' else 'BLANK1')
    return col


TIPS = "tips"


def tip(layout, context, text):
    """A line of help that tells no state (2.5.68, his words 12-19: "These huge text boxes of tool tips,
    need to be collapsed or hidden by default"). Drawn only while the ? in the 3D view's top bar is on."""
    if is_open(context.scene, TIPS, True):
        note(layout, context, text, 'INFO')


def folded(layout, context, title, key, icon='NONE'):
    """A one-line heading that starts folded. Returns its body, or None while folded."""
    open_ = is_open(context.scene, key, True)
    row = layout.row()
    row.alignment = 'LEFT'
    op = row.operator("scene_forge.fold", text=title, emboss=False,
                      icon='DISCLOSURE_TRI_DOWN' if open_ else 'DISCLOSURE_TRI_RIGHT')
    op.key, op.closed = key, True
    if icon != 'NONE':
        row.label(text="", icon=icon)
    return margins(layout, 0.8) if open_ else None


def flow(layout, context, items, draw, most=0):
    """Small buttons side by side, starting a new line when the next does not fit.
    items: [(text, anything)]; draw(row, text, thing)."""
    room = (min(width(context) or 420, most or MAX_WIDTH)) - 60
    col = layout.column()
    row, used = None, 0
    for text, thing in items:
        need = 7.0 * len(text) + 40
        if row is None or used + need > room:
            row, used = col.row(), 0
            row.alignment = 'LEFT'
        draw(row, text, thing)
        used += need
    return col


class SSF_OT_Fold(bpy.types.Operator):
    """Open or fold this section"""
    bl_idname = "scene_forge.fold"
    bl_label = "Fold"
    bl_options = {'INTERNAL'}
    key: bpy.props.StringProperty(options={'HIDDEN'})
    closed: bpy.props.BoolProperty(options={'HIDDEN'})

    @classmethod
    def description(cls, _context, properties):
        return ("Show or hide Stellar Forge's help lines, on every tab and window" if properties.key == TIPS
                else "Open or fold this section")

    def execute(self, context):
        context.scene[FOLD_KEY + self.key] = int(is_open(context.scene, self.key, self.closed))
        return {'FINISHED'}


# ---------------------------------------------------------------------------------------------
# Windows
# ---------------------------------------------------------------------------------------------

def page_of(screen):
    """The page a window's screen shows, "" for any window this add-on did not open."""
    if screen is None or getattr(screen, "show_fullscreen", False):
        return ""
    areas = getattr(screen, "areas", None)
    if areas is None or len(areas) != 1 or areas[0].type != 'PROPERTIES':
        return ""
    return screen.get(PAGE_KEY, "")


def page_windows(wm, page, main=None):
    """Open windows showing this page. A window from before 2.5.65 has no page: it is the Scene Builder."""
    out = []
    for w in wm.windows:
        areas = w.screen.areas
        if w != main and len(areas) == 1 and areas[0].type == 'PROPERTIES' \
                and w.screen.get(PAGE_KEY, "BUILDER") == page:
            out.append(w)
    return out


def _to_scene_tab(window_ptr, tries=20):
    """Put the window's Properties editor on the Scene tab. Its tab list is empty until
    it has drawn once (PROVEN, 3.6.23: setting it at once fails), so this runs on a timer."""
    def go():
        nonlocal tries
        tries -= 1
        for w in bpy.context.window_manager.windows:
            if w.as_pointer() == window_ptr:
                space = w.screen.areas[0].spaces.active
                try:
                    space.context = 'SCENE'
                    return None
                except TypeError:
                    break
        else:
            return None
        return 0.1 if tries > 0 else None
    bpy.app.timers.register(go, first_interval=0.05)


def open_page(op, context, page):
    """Open a page in its own window, once."""
    name = PAGES[page]
    wm = context.window_manager
    if bpy.app.background or context.window is None:
        op.report({'WARNING'}, f"{name} needs a Blender window.")
        return {'CANCELLED'}
    there = page_windows(wm, page, context.window)
    if there:
        there[0].screen[PAGE_KEY] = page
        op.report({'INFO'}, f"The {name} window is already open (look behind this one or on your other screen).")
        return {'FINISHED'}
    screen = context.window.screen
    area = next((a for a in screen.areas if a.type == 'VIEW_3D'), None) or context.area or screen.areas[0]
    region = next((r for r in area.regions if r.type == 'WINDOW'), None)
    before = {w.as_pointer() for w in wm.windows}
    with context.temp_override(window=context.window, area=area, region=region):
        bpy.ops.screen.area_dupli('INVOKE_DEFAULT')
    new = [w for w in wm.windows if w.as_pointer() not in before]
    if not new:
        op.report({'WARNING'}, "Blender did not open a new window.")
        return {'CANCELLED'}
    new[0].screen.areas[0].type = 'PROPERTIES'
    new[0].screen[PAGE_KEY] = page
    _to_scene_tab(new[0].as_pointer())
    op.report({'INFO'}, f"{name} opened in its own window; it is saved with the .blend.")
    return {'FINISHED'}


class SSF_OT_OpenPage(bpy.types.Operator):
    bl_idname = "scene_forge.open_page"
    bl_label = "Open Window"
    page: bpy.props.StringProperty(options={'HIDDEN'})

    @classmethod
    def description(cls, _context, properties):
        return {"POSES": "Open Poses in its own window: saved poses, game poses and recorded takes",
                "ATTACH": "Open Attach in its own window: markers, contact point, bone tracking, hands and props",
                "BROWSER": "Open the Pack Browser in its own window: installed OSF packs and FF versions of their scenes",
                }.get(properties.page, "Open this page in its own window")

    def execute(self, context):
        if self.page not in PAGES:
            return {'CANCELLED'}
        return open_page(self, context, self.page)


# Blender's own Scene tab panels (Scene, Units, Gravity ...) would sit above the page in a window
# this add-on opened. They are registered again with a poll that says no in those windows only, and
# put back when the add-on is turned off. Every other Properties editor is as it was.
_hidden = []     # [(panel class, its own poll or None)]


def _scene_panels():
    found = [c for c in bpy.types.Panel.__subclasses__()]
    for c in found:
        found.extend(s for s in c.__subclasses__() if s not in found)
    return [c for c in found if c.__name__.startswith("SCENE_PT_") and c.__module__.startswith("bl_ui.")
            and getattr(c, "is_registered", False)]


def _register_again(panels, change):
    """Unregister these panels (children first), change the parents, register them again in order."""
    roots = [c for c in panels if not getattr(c, "bl_parent_id", "")]
    kids = [c for c in panels if getattr(c, "bl_parent_id", "")]
    names = {c.__name__ for c in roots}
    ordered, left = list(roots), list(kids)
    while left:
        ready = [c for c in left if c.bl_parent_id in names]
        if not ready:
            ordered += left
            break
        ordered += ready
        names |= {c.__name__ for c in ready}
        left = [c for c in left if c not in ready]
    for c in reversed(ordered):
        bpy.utils.unregister_class(c)
    try:
        for c in roots:
            change(c)
    finally:
        for c in ordered:
            try:
                bpy.utils.register_class(c)
            except ValueError as err:      # never leave one of Blender's own panels out
                print(f"Stellar Scene Forge: {c.__name__} is left as it was: {err}")
                if c in dict(_hidden):
                    _restore(c, dict(_hidden)[c])
                bpy.utils.register_class(c)


def _restore(c, own):
    if own is not None:
        c.poll = own
    elif "poll" in c.__dict__:
        del c.poll


def hide_scene_panels():
    if _hidden:
        return

    def change(c):
        own = c.__dict__.get("poll")
        was = getattr(c, "poll", None)

        def poll(_cls, context):     # Blender wants exactly these two arguments
            if page_of(getattr(context, "screen", None)):
                return False
            return was(context) if was is not None else True
        _hidden.append((c, own))
        c.poll = classmethod(poll)
    try:
        _register_again(_scene_panels(), change)
    except Exception as err:   # the pages still work, with Blender's panels above them
        print(f"Stellar Scene Forge: could not tidy its windows: {err}")


def show_scene_panels():
    if not _hidden:
        return
    own = dict(_hidden)

    def change(c):
        if c in own:
            _restore(c, own[c])
    try:
        _register_again(_scene_panels(), change)
    except Exception as err:
        print(f"Stellar Scene Forge: could not put Blender's Scene panels back: {err}")
    _hidden.clear()


classes = (SSF_OT_Fold, SSF_OT_OpenPage)
