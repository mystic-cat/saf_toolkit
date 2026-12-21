"""A stand-in for Blender's UILayout that records what a panel draws (for headless tests)."""


class Recorder:
    """Stands in for a UILayout: records what is drawn, in order."""

    def __init__(self, log=None):
        self.log = [] if log is None else log

    def _child(self, *_a, **_k):
        return Recorder(self.log)

    box = row = column = split = column_flow = grid_flow = _child

    def prop(self, data, name, **kw):
        self.log.append(("prop", name, kw.get("text")))

    def prop_enum(self, data, name, value, **kw):
        self.log.append(("prop", name, kw.get("text") or value))

    def label(self, text="", **_kw):
        self.log.append(("label", text))

    def operator(self, idname, text=None, **_kw):
        self.log.append(("operator", idname, text))

        class Props:
            def __setattr__(self, k, v):
                object.__setattr__(self, k, v)
        return Props()

    def separator(self, **_kw):
        pass

    def template_list(self, *a, **k):
        self.log.append(("list",))

    def __getattr__(self, name):          # enabled, alert, scale_y, operator_context ...
        if name.startswith("__"):
            raise AttributeError(name)
        return None

    def __setattr__(self, name, value):
        if name == "log":
            object.__setattr__(self, name, value)
