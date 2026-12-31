"""The Interaction graph window (2.5.123). His words (12-30) on the outline in the sidebar: "pretty difficult
to look at ... probably needs its own panel similar to the scene builder ... Is there anyway to build it like
a graph? When nodes and arrows the point to the paths and branches?"

It is a node editor with our own tree type. The interaction itself stays in the Scene Builder's scene
(interact_bl): the boxes are a view of it, made again whenever the two differ, and only their places are kept
here. The arrows are drawn by us (graph.ways), because Blender's have no heads and cross the boxes on the way
back. Pulling from a dot to a box makes one of Blender's links: consume() reads it as "this leads there now"
and takes the link away again."""
import textwrap

import bpy

from . import graph
from . import interact
from . import interact_bl as ib
from . import look
from . import playset

TREE_ID, SOCKET_ID = "SSFInteractionTree", "SSFInteractionSocket"
BEGIN_ID, PIECE_ID, END_ID = "SSFInteractionBegin", "SSFInteractionPiece", "SSFInteractionEnd"
WIDTH = {interact.IDLE: 230, interact.MOVE: 170}
SMALL = 130
IDLE_COLOR, MOVE_COLOR, ENDS_COLOR = (0.13, 0.22, 0.32), (0.22, 0.22, 0.22), (0.13, 0.24, 0.16)
TITLES = {IDLE_COLOR: (0.16, 0.42, 0.68), MOVE_COLOR: (0.40, 0.40, 0.40), ENDS_COLOR: (0.20, 0.50, 0.28)}
ROW = 22.0              # one row of a box
OUT_Y, IN_UP = 36.0, 16.0   # the first outgoing dot under a box's top; the incoming dot over its bottom
_timer = {"on": False}


def scene_of(tree):
    return next((s for s in bpy.data.scenes if s.ssf_graph == tree), None) if tree is not None else None


def key_of(node, found):
    """The box's key in graph.py, or None when it stands for nothing."""
    if node.bl_idname == BEGIN_ID:
        return graph.BEGIN
    if node.bl_idname == END_ID:
        return graph.END
    return interact.index_of(found, node.piece) if node.bl_idname == PIECE_ID else None


def _outputs(piece):
    """The edges that get a dot: all of them, or one empty (-1) on a move that leads nowhere."""
    return list(range(len(piece["edges"]))) or ([-1] if piece["kind"] == interact.MOVE else [])


def _wrap(text, kind):
    return textwrap.wrap(text, WIDTH[kind] // 7)


def _size(sd, found, k):
    if k in (graph.BEGIN, graph.END):
        return SMALL, 70
    st = sd.stages[k]
    rows = len(_outputs(found[k])) + 2 + (1 if found[k]["kind"] == interact.IDLE else 0)
    rows += 2 if st.status == ib.FRESH else len(_wrap(st.status, found[k]["kind"])) + 1 if st.status else 0
    return WIDTH[found[k]["kind"]], 34 + rows * 24


# ---------------------------------------------------------------------------------------------
# Keeping the boxes and the interaction the same
# ---------------------------------------------------------------------------------------------

def in_step(scene):
    """True when the graph shows the interaction as it is."""
    tree, sd = scene.ssf_graph, scene.ssf_scene
    if tree is None:
        return True
    found = ib.pieces(sd) if sd.shape == 'TREE' else []
    if len(tree.links):
        return False
    if len(tree.nodes) != (len(found) + 2 if found else 0):
        return False
    seen = set()
    for node in tree.nodes:
        k = key_of(node, found)
        if k is None or k in seen:
            return False
        seen.add(k)
        if isinstance(k, int) and [s.edge for s in node.outputs] != _outputs(found[k]):
            return False
    return True


def refresh(scene, tidy=False):
    """Make the boxes match the interaction. A box he has moved stays where he put it, unless tidy."""
    tree, sd = scene.ssf_graph, scene.ssf_scene
    if tree is None:
        return
    found = ib.pieces(sd) if sd.shape == 'TREE' else []
    tree.links.clear()
    boxes = {}
    for node in list(tree.nodes):
        k = key_of(node, found) if found else None
        if k is None or k in boxes:        # a piece taken out, or a copy of a box
            tree.nodes.remove(node)
        else:
            boxes[k] = node
    if not found:
        return
    new = set()
    for k in [graph.BEGIN, *range(len(found)), graph.END]:
        if k not in boxes:
            node = tree.nodes.new({graph.BEGIN: BEGIN_ID, graph.END: END_ID}.get(k, PIECE_ID))
            node.select = False
            if isinstance(k, int):
                node.piece, node.width = found[k]["id"], WIDTH[found[k]["kind"]]
            boxes[k] = node
            new.add(k)
        if isinstance(k, int):
            node = boxes[k]
            node.use_custom_color, node.color = True, IDLE_COLOR if found[k]["kind"] == interact.IDLE else MOVE_COLOR
            want = _outputs(found[k])
            if [s.edge for s in node.outputs] != want:
                node.outputs.clear()
                for n in want:
                    node.outputs.new(SOCKET_ID, "").edge = n
    pos = graph.place(found, sd.entry, {k: _size(sd, found, k) for k in boxes})
    his = {} if tidy else {k: n for k, n in boxes.items() if k not in new and _moved(n)}
    for k, node in boxes.items():
        x, y = pos[k]
        if k not in his:
            # what a box he moved leads to comes along with it the first time it is made
            up = next((p for p in his if k in new and k in graph.targets(found, p, sd.entry)), None)
            if up is not None:
                x, y = x + his[up].location.x - pos[up][0], y + his[up].location.y - pos[up][1]
            node.location = (x, y)
        node.auto = pos[k] if k in his else (x, y)
    redraw()


def _moved(node):
    return abs(node.location.x - node.auto[0]) > 1 or abs(node.location.y - node.auto[1]) > 1


def lead(scene, node, socket, goal):
    """An arrow was pulled from a box's dot to another box. Returns what changed, "" for nothing."""
    sd = scene.ssf_scene
    found = ib.pieces(sd)
    src, dst = key_of(node, found), key_of(goal, found)
    if src is None or dst is None or dst == graph.BEGIN or src == graph.END:
        return ""
    if src == graph.BEGIN:
        if dst == graph.END:
            return ""
        sd.entry = found[dst]["id"]
        return f"The scene begins with {interact.title(found[dst]['id'])}"
    to = interact.END if dst == graph.END else found[dst]["id"]
    st = sd.stages[src]
    name = interact.title(found[src]["id"])
    if socket.edge < 0:
        ib._put_edges(st, [ib.go_on(to)])
    elif socket.edge < len(st.edges):
        e = st.edges[socket.edge]
        e.to = to
        name = f"{name}, {e.label or 'then'}"
    return f"{name} leads to {'the end' if to == interact.END else interact.title(to)} now"


def consume(scene):
    """Read the links he pulled, take them away and bring the boxes up to date."""
    tree = scene.ssf_graph
    if tree is None:
        return []
    said = [lead(scene, l.from_node, l.from_socket, l.to_node) for l in tree.links]
    said = [s for s in said if s]
    tree.links.clear()
    refresh(scene)
    if said:
        playset.stop(bpy.context)
        ib.check(scene)
    return said


def _later():
    _timer["on"] = False
    for scene in bpy.data.scenes:
        if in_step(scene):
            continue
        said = consume(scene)
        if said:
            wm = bpy.context.window_manager
            try:
                with bpy.context.temp_override(window=wm.windows[0]):
                    bpy.ops.ed.undo_push(message="Lead an Arrow")
            except (RuntimeError, IndexError):
                pass
    return None


def soon():
    """Bring the graph up to date once Blender is done with what it is doing (drawing, or adding a link)."""
    if not _timer["on"] and not bpy.app.background:
        _timer["on"] = True
        bpy.app.timers.register(_later, first_interval=0.0)


def redraw():
    for w in bpy.context.window_manager.windows:
        for area in w.screen.areas:
            if area.type == 'NODE_EDITOR':
                area.tag_redraw()


@bpy.app.handlers.persistent
def _on_load(_dummy=None):
    _timer["on"] = False       # a timer does not survive loading a file


# ---------------------------------------------------------------------------------------------
# The tree type, its dots and boxes
# ---------------------------------------------------------------------------------------------

class SSF_InteractionTree(bpy.types.NodeTree):
    """A Stellar Scene Forge interaction: idles, choices and moves"""
    bl_idname = TREE_ID
    bl_label = "Interaction (Scene Forge)"
    bl_icon = 'OUTLINER'

    def update(self):
        soon()


class SSF_InteractionSocket(bpy.types.NodeSocket):
    bl_idname = SOCKET_ID
    bl_label = "Way"
    edge: bpy.props.IntProperty(default=-1)

    def draw_color(self, _context, _node):
        return (0.85, 0.85, 0.85, 1.0)

    def draw(self, context, layout, node, _text):
        if not self.is_output:
            layout.label(text="")
            return
        scene = scene_of(self.id_data)
        if scene is None or node.bl_idname != PIECE_ID:
            layout.label(text="")
            return
        sd = scene.ssf_scene
        i = interact.index_of([{"id": st.node_id} for st in sd.stages], node.piece)
        if i is None:
            return
        if not 0 <= self.edge < len(sd.stages[i].edges):
            layout.label(text="leads nowhere yet", icon='ERROR')
            return
        e = ib.edge_dict(sd.stages[i].edges[self.edge])
        if not interact.is_choice(e):
            layout.label(text="then " + _goal(e["to"]))
            return
        row = layout.row(align=True)
        playing = ib.walking()
        if playing is not None:
            w = playing["walk"]
            here = w["tree"][w["piece"]]["id"] == node.piece
            row.enabled = here and (not e["needs"] or scene.ssf_play_needs)
            row.operator("scene_forge.play_choice", text=e["label"] or e["id"],
                         depress=w["pending"] == self.edge and here).edge = self.edge
            return
        op = row.operator("scene_forge.choice_edit", text=choice_text(e))
        op.index, op.edge = i, self.edge


def _goal(to):
    return "the scene ends" if to == interact.END else interact.title(to) if to else "nowhere yet"


def choice_text(e):
    """A choice's words on its row: what the player reads, then what is special about it."""
    more = [w for w in ("Space" if e["default"] else "", f"needs {e['needs']}" if e["needs"] else "",
                        "after the loop" if e["finish"] else "") if w]
    return (e["label"] or e["id"]) + (f"  ({', '.join(more)})" if more else "")


class _Box:
    @classmethod
    def poll(cls, tree):
        return tree.bl_idname == TREE_ID


class SSF_InteractionBegin(_Box, bpy.types.Node):
    """Where the scene begins. Pull its dot to another box to begin there"""
    bl_idname = BEGIN_ID
    bl_label = "Scene Begins"
    auto: bpy.props.FloatVectorProperty(size=2)     # where refresh() put it: elsewhere means he moved it

    def init(self, _context):
        self.outputs.new(SOCKET_ID, "")
        self.width = SMALL
        self.use_custom_color, self.color = True, ENDS_COLOR


class SSF_InteractionEnd(_Box, bpy.types.Node):
    """The scene is over. Pull a choice's dot here to make it end the scene"""
    bl_idname = END_ID
    bl_label = "Scene Ends"
    auto: bpy.props.FloatVectorProperty(size=2)

    def init(self, _context):
        self.inputs.new(SOCKET_ID, "")
        self.width = SMALL
        self.use_custom_color, self.color = True, ENDS_COLOR


class SSF_InteractionPiece(_Box, bpy.types.Node):
    """An idle or a move of the interaction"""
    bl_idname = PIECE_ID
    bl_label = "Piece"
    piece: bpy.props.StringProperty()
    auto: bpy.props.FloatVectorProperty(size=2)

    def init(self, _context):
        self.inputs.new(SOCKET_ID, "")

    def draw_label(self):
        scene = scene_of(self.id_data)
        st = next((s for s in scene.ssf_scene.stages if s.node_id == self.piece), None) if scene else None
        kind = "" if st is None else "   (idle)" if st.piece_kind == interact.IDLE else "   (move)"
        return interact.title(self.piece) + kind

    def draw_buttons(self, context, layout):
        scene = scene_of(self.id_data)
        if scene is None:
            return
        sd = scene.ssf_scene
        i = next((n for n, st in enumerate(sd.stages) if st.node_id == self.piece), None)
        if i is None:
            return
        st = sd.stages[i]
        playing = ib.walking() is not None
        col = layout.column()
        col.enabled = not playing
        now = ib.shown(scene) == i
        col.operator("scene_forge.piece_show", text="Working on This" if now else "Animate", depress=now).index = i
        if st.piece_kind == interact.IDLE:
            col.operator("scene_forge.choice_add", icon='ADD').index = i
        if st.status == ib.FRESH:
            row = col.row()
            row.active = False
            row.label(text="Not animated yet")
            col.operator("scene_forge.piece_from_pack", icon='IMPORT').index = i
        elif st.status:
            lines = col.column(align=True)
            for n, line in enumerate(_wrap(st.status[0].upper() + st.status[1:], st.piece_kind)):
                lines.label(text=line)
            sub = col.row()
            sub.alert = True
            sub.operator("scene_forge.piece_match", text="Fix Its Ends", icon='ERROR').index = i


# ---------------------------------------------------------------------------------------------
# Arrows
# ---------------------------------------------------------------------------------------------

def _spot(node, scale):
    """The box (left, top, right, bottom) in the units of node.location."""
    x, y = node.location
    up = node.parent
    while up is not None:
        x, y, up = x + up.location.x, y + up.location.y, up.parent
    w, h = node.dimensions[0] / scale, node.dimensions[1] / scale
    return (x, y, x + (w or node.width), y - (h or 100))


def arrows(scene, scale=1.0):
    """[(points, back, from box, to box)] of every arrow, in the units of node.location."""
    tree, sd = scene.ssf_graph, scene.ssf_scene
    found = ib.pieces(sd)
    nodes = {key_of(n, found): n for n in tree.nodes}
    nodes.pop(None, None)
    boxes = {k: _spot(n, scale) for k, n in nodes.items()}
    asked, who = [], []
    for k, node in nodes.items():
        for n, t in enumerate(graph.targets(found, k, sd.entry)):
            if t not in nodes:
                continue
            a, b = boxes[k], boxes[t]
            mid = (a[1] + a[3]) / 2 if node.hide else a[1] - OUT_Y - n * ROW
            into = (b[1] + b[3]) / 2 if nodes[t].hide else b[3] + IN_UP
            asked.append((k, (a[2], mid), t, (b[0], into)))
            who.append((node, nodes[t]))
    return [(points, back, *pair) for (points, back), pair in zip(graph.ways(asked, boxes), who)]


def _is_ours(context):
    space = context.space_data
    tree = getattr(space, "node_tree", None) if space is not None and space.type == 'NODE_EDITOR' else None
    return tree if tree is not None and tree.bl_idname == TREE_ID else None


def _zoom(region):
    at = region.view2d.view_to_region
    return max(0.01, (at(1000, 0, clip=False)[0] - at(0, 0, clip=False)[0]) / 1000)


_sizes = {}        # box -> its size when the arrows were drawn


def _draw_again():
    redraw()
    return None


def _draw_titles():
    """Our own title on every box: Blender paints every add-on's boxes red, which looks like an error."""
    context = bpy.context
    tree = _is_ours(context)
    if tree is None:
        return
    # The arrows and the frame are drawn before the boxes, so a box that has just grown (a warning in it)
    # had them at its old size: once more, now that Blender has measured it (2.5.124).
    if any(_sizes.get(n.name, d) != d for n, d in ((n, tuple(n.dimensions)) for n in tree.nodes)) and not bpy.app.timers.is_registered(_draw_again):
        bpy.app.timers.register(_draw_again, first_interval=0.01)
    import blf
    import gpu
    from gpu_extras.batch import batch_for_shader
    scale, zoom = look.ui_scale(context), _zoom(context.region)
    at = context.region.view2d.view_to_region
    flat = gpu.shader.from_builtin('UNIFORM_COLOR')
    size = 12.5 * scale * zoom
    for node in tree.nodes:
        if node.hide or node.bl_idname not in (BEGIN_ID, END_ID, PIECE_ID):
            continue
        l, t, r, _b = _spot(node, scale)
        x0, y1 = at(l * scale, t * scale, clip=False)
        x1, y0 = at(r * scale, (t - 20) * scale, clip=False)
        if x1 < 0 or y1 < 0 or x0 > context.region.width or y0 > context.region.height:
            continue
        own = min(TITLES, key=lambda c: sum(abs(a - b) for a, b in zip(c, node.color)))
        flat.bind()
        flat.uniform_float("color", (*TITLES[own], 1.0))
        batch_for_shader(flat, 'TRI_STRIP', {"pos": [(x0, y0, 0), (x1, y0, 0), (x0, y1, 0), (x1, y1, 0)]}).draw(flat)
        if size < 4:
            continue
        pad, base = 8 * scale * zoom, y0 + (y1 - y0 - size * 0.72) / 2
        kind = {IDLE_COLOR: "idle", MOVE_COLOR: "move"}.get(own, "")
        blf.size(0, size * 0.85)
        room = x1 - pad - (blf.dimensions(0, kind)[0] + pad if kind else 0)
        blf.color(0, 1.0, 1.0, 1.0, 0.65)
        blf.position(0, x1 - pad - blf.dimensions(0, kind)[0], base, 0)
        blf.draw(0, kind)
        blf.size(0, size)
        blf.color(0, 1.0, 1.0, 1.0, 1.0)
        text = node.bl_label if node.bl_idname != PIECE_ID else interact.title(node.piece)
        while len(text) > 3 and blf.dimensions(0, text)[0] > room - x0 - pad:
            text = text.rstrip(".")[:-1] + "..." if not text.endswith("...") else text[:-4] + "..."
        blf.position(0, x0 + pad, base, 0)
        blf.draw(0, text)


def _draw_arrows():
    context = bpy.context
    tree = _is_ours(context)
    scene = scene_of(tree)
    if scene is None:
        return
    if not in_step(scene):
        soon()
        return
    _sizes.clear()
    _sizes.update({n.name: tuple(n.dimensions) for n in tree.nodes})
    import gpu
    from gpu_extras.batch import batch_for_shader
    scale = look.ui_scale(context)
    zoom = _zoom(context.region)
    line, flat = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR'), gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    playing = ib.walking()
    now = playing["walk"]["tree"][playing["walk"]["piece"]]["id"] if playing else None
    if now is None:
        i = ib.shown(scene)
        now = scene.ssf_scene.stages[i].node_id if i is not None else None
    chosen = any(n.select for n in tree.nodes)
    every = arrows(scene, scale)
    for lit in (False, True):         # the selected box's arrows over the others
        for points, back, a, b in every:
            if (a.select or b.select) != lit:
                continue
            color = (1.0, 0.75, 0.3, 1.0) if lit else (0.62, 0.72, 0.80, 0.55 if chosen else 0.9) if back else \
                (0.92, 0.92, 0.92, 0.55 if chosen else 0.95)
            pts = [(x * scale, y * scale, 0.0) for x, y in points]
            tip = pts[-1]
            pts[-1] = (tip[0] - 12 * scale, tip[1], 0.0)
            line.bind()
            line.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
            line.uniform_float("lineWidth", max(1.5, 3.0 * scale * zoom))
            line.uniform_float("color", color)
            batch_for_shader(line, 'LINE_STRIP', {"pos": pts}).draw(line)
            flat.bind()
            flat.uniform_float("color", color)
            x, y, s = tip[0] - 3 * scale, tip[1], scale
            batch_for_shader(flat, 'TRIS', {"pos": [(x, y, 0), (x - 13 * s, y + 7 * s, 0), (x - 13 * s, y - 7 * s, 0)]}).draw(flat)
    node = next((n for n in tree.nodes if n.bl_idname == PIECE_ID and n.piece == now), None)
    if node is not None:              # a frame round the box he is working on, or the one playing
        l, t, r, b = (v * scale for v in _spot(node, scale))
        m = 5 * scale
        ring = [(l - m, t + m, 0), (r + m, t + m, 0), (r + m, b - m, 0), (l - m, b - m, 0), (l - m, t + m, 0)]
        line.bind()
        line.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
        line.uniform_float("lineWidth", max(2.0, 4.0 * scale * zoom))
        line.uniform_float("color", (0.35, 0.9, 0.45, 1.0) if playing else (0.35, 0.65, 1.0, 1.0))
        batch_for_shader(line, 'LINE_STRIP', {"pos": ring}).draw(line)
    gpu.state.blend_set('NONE')


# ---------------------------------------------------------------------------------------------
# The window
# ---------------------------------------------------------------------------------------------

def ensure(scene):
    """The scene's graph, made if there is none, up to date."""
    if scene.ssf_graph is None:
        scene.ssf_graph = bpy.data.node_groups.new("Interaction", TREE_ID)
    refresh(scene)
    return scene.ssf_graph


def fit(window, area, region, tree):
    """The whole graph as large as the window takes it: Blender's own View All leaves half of it empty."""
    if not len(tree.nodes):
        return
    scale = look.ui_scale(bpy.context)
    spots = [_spot(n, scale) for n in tree.nodes]
    wide = (max(s[2] for s in spots) - min(s[0] for s in spots) + 130) * scale
    high = (max(s[1] for s in spots) - min(s[3] for s in spots) + 120) * scale
    at = region.view2d.region_to_view
    with bpy.context.temp_override(window=window, area=area, region=region):
        smooth, bpy.context.preferences.view.smooth_view = bpy.context.preferences.view.smooth_view, 0
        try:
            bpy.ops.node.view_all()
            for _ in range(8):
                now = at(region.width, 0)[0] - at(0, 0)[0]
                shape = region.height / region.width
                off = now - max(wide, high / shape, region.width / 1.2)     # never larger than life
                if off < now * 0.02:
                    break
                bpy.ops.view2d.zoom('EXEC_DEFAULT', deltax=off * 0.6, deltay=off * 0.6 * shape)
        finally:
            bpy.context.preferences.view.smooth_view = smooth


def _view_all(window_ptr, tries=20):
    """Fit the whole graph in the window, once its boxes have been drawn and have a size."""
    def go():
        nonlocal tries
        tries -= 1
        for w in bpy.context.window_manager.windows:
            if w.as_pointer() == window_ptr:
                area = w.screen.areas[0]
                if area.type != 'NODE_EDITOR' or tries <= 0:
                    return None
                tree = area.spaces.active.node_tree
                if tree is None or not all(n.dimensions[0] for n in tree.nodes):
                    area.tag_redraw()
                    return 0.1
                region = next(r for r in area.regions if r.type == 'WINDOW')
                fit(w, area, region, tree)
                return None
        return None
    bpy.app.timers.register(go, first_interval=0.1)


class SSF_OT_GraphOpen(bpy.types.Operator):
    """Open the interaction as a graph in its own window: a box for every idle and move, an arrow for every way between them"""
    bl_idname = "scene_forge.graph_open"
    bl_label = "Open Interaction Graph"

    def execute(self, context):
        scene = context.scene
        if scene.ssf_scene.shape != 'TREE' or not len(scene.ssf_scene.stages):
            self.report({'WARNING'}, "No interaction in this file yet: New... > Interaction.")
            return {'CANCELLED'}
        tree = ensure(scene)
        wm = context.window_manager
        if bpy.app.background or context.window is None:
            self.report({'WARNING'}, "The graph needs a Blender window.")
            return {'CANCELLED'}
        for w in wm.windows:
            for area in w.screen.areas:
                if area.type == 'NODE_EDITOR' and area.spaces.active.node_tree == tree:
                    self.report({'INFO'}, "The graph is already open (look behind this window or on your other screen).")
                    return {'FINISHED'}
        area = next((a for a in context.window.screen.areas if a.type == 'VIEW_3D'), None) or context.window.screen.areas[0]
        region = next((r for r in area.regions if r.type == 'WINDOW'), None)
        before = {w.as_pointer() for w in wm.windows}
        with context.temp_override(window=context.window, area=area, region=region):
            bpy.ops.screen.area_dupli('INVOKE_DEFAULT')
        new = next((w for w in wm.windows if w.as_pointer() not in before), None)
        if new is None:
            self.report({'WARNING'}, "Blender did not open a new window.")
            return {'CANCELLED'}
        area = new.screen.areas[0]
        area.ui_type = TREE_ID
        area.spaces.active.node_tree = tree
        area.spaces.active.show_region_ui = False
        area.spaces.active.show_region_toolbar = False
        _view_all(new.as_pointer())
        return {'FINISHED'}


class SSF_OT_GraphTidy(bpy.types.Operator):
    """Put every box back in columns, from the beginning to the right. Boxes you have moved are moved too"""
    bl_idname = "scene_forge.graph_tidy"
    bl_label = "Tidy Up"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if context.scene.ssf_graph is None:
            return {'CANCELLED'}
        refresh(context.scene, tidy=True)
        if not bpy.app.background and _is_ours(context) and context.area is not None:
            fit(context.window, context.area, next(r for r in context.area.regions if r.type == 'WINDOW'), context.scene.ssf_graph)
        return {'FINISHED'}


class SSF_OT_PieceRemove(bpy.types.Operator):
    """Take the selected boxes out of the interaction, with the choices that lead to them. Their animations stay in the file"""
    bl_idname = "scene_forge.piece_remove"
    bl_label = "Take Out"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return scene_of(_is_ours(context)) == context.scene

    def execute(self, context):
        return remove(self, context.scene)


def remove(op, scene):
    sd = scene.ssf_scene
    ids = [n.piece for n in scene.ssf_graph.nodes if n.select and n.bl_idname == PIECE_ID]
    if not ids:
        op.report({'INFO'}, "Select an idle or a move first. The beginning and the end always stay.")
        return {'CANCELLED'}
    if sd.entry in ids:
        op.report({'WARNING'}, f"The scene begins with {interact.title(sd.entry)}: pull the dot of Scene Begins to another box first.")
        return {'CANCELLED'}
    playset.stop(bpy.context)
    choices = []
    for st in sd.stages:
        for n in reversed(range(len(st.edges))):
            if st.edges[n].to in ids:
                if st.node_id not in ids and st.edges[n].label:
                    choices.append(st.edges[n].label)
                st.edges.remove(n)
    for i in reversed(range(len(sd.stages))):
        if sd.stages[i].node_id in ids:
            sd.stages.remove(i)
    refresh(scene)
    ib.check(scene)
    text = f"{', '.join(interact.title(i) for i in ids)} taken out"
    if choices:
        text += f", with the choice(s) {', '.join(choices)}"
    op.report({'INFO'}, text + "; the animations are still in the file")
    return {'FINISHED'}


def draw_header(self, context):
    """Our buttons in the graph window's top bar."""
    tree = _is_ours(context)
    if tree is None:
        return
    scene = scene_of(tree)
    layout = self.layout
    if scene is None or scene != context.scene:
        layout.label(text="This graph belongs to another scene", icon='INFO')
        return
    row = layout.row(align=True)
    if ib.walking() is not None:
        row.operator("scene_forge.play_stop", text="Stop Playing", icon='SNAP_FACE')
        layout.prop(scene, "ssf_play_needs")
        return
    row.operator("scene_forge.play_interaction", text="Play", icon='PLAY')
    row.operator("scene_forge.play_interaction", text="From Here").here = True
    row = layout.row(align=True)
    row.operator("scene_forge.pieces_check", icon='CHECKMARK')
    row.operator("scene_forge.graph_tidy")
    layout.operator("scene_forge.export_interaction", text="Save/Export", icon='FILE_TICK')


classes = (SSF_InteractionTree, SSF_InteractionSocket, SSF_InteractionBegin, SSF_InteractionEnd, SSF_InteractionPiece,
           SSF_OT_GraphOpen, SSF_OT_GraphTidy, SSF_OT_PieceRemove)
_handles, _keys = [], []


def register_props():
    bpy.types.Scene.ssf_graph = bpy.props.PointerProperty(type=bpy.types.NodeTree)
    bpy.types.NODE_HT_header.prepend(draw_header)
    bpy.app.handlers.load_post.append(_on_load)
    if not bpy.app.background:
        _handles.append(bpy.types.SpaceNodeEditor.draw_handler_add(_draw_arrows, (), 'WINDOW', 'PRE_VIEW'))
        _handles.append(bpy.types.SpaceNodeEditor.draw_handler_add(_draw_titles, (), 'WINDOW', 'POST_PIXEL'))
    conf = bpy.context.window_manager.keyconfigs.addon
    if conf is not None:       # none in a Blender without a window
        km = conf.keymaps.new(name="Node Editor", space_type='NODE_EDITOR')
        for key in ('X', 'DEL'):
            _keys.append((km, km.keymap_items.new("scene_forge.piece_remove", key, 'PRESS')))


def unregister_props():
    if bpy.app.timers.is_registered(_draw_again):
        bpy.app.timers.unregister(_draw_again)
    for km, item in _keys:
        km.keymap_items.remove(item)
    _keys.clear()
    for h in _handles:
        bpy.types.SpaceNodeEditor.draw_handler_remove(h, 'WINDOW')
    _handles.clear()
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    bpy.types.NODE_HT_header.remove(draw_header)
    del bpy.types.Scene.ssf_graph
