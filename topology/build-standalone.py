#!/usr/bin/env python3
"""Build renderer-demo-standalone.html from renderer-demo.html.

Self-contained single-file demo: inlines core.js, v3-decoder.js, renderer.js,
animator.js, the sample model, and the three FULL v3 binaries as base64
(window.TOPO_V3_BYTES), so the demo runs v3 with no fetch at all.
Default set is lucide (2,410 icons).

Re-run after any change to renderer-demo.html, renderer.js,
animator.js, v3-decoder.js, or the v3 binaries.
"""
import base64
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def inline_js(path):
    s = open(os.path.join(HERE, path)).read()
    # Guard against a stray </script> inside the inlined JS.
    return s.replace("</script", "<\\/script")


def b64_file(path):
    with open(os.path.join(HERE, path), "rb") as f:
        return base64.b64encode(f.read()).decode("ascii")


def main():
    html = open(os.path.join(HERE, "renderer-demo.html")).read()

    replacements = [
        ('<script src="core.js"></script>',
         "<script>\n" + inline_js("core.js") + "\n</script>"),
        ('<script src="v3-decoder.js"></script>',
         "<script>\n" + inline_js("v3-decoder.js") + "\n</script>"),
        ('<script src="renderer.js"></script>',
         "<script>\n" + inline_js("renderer.js") + "\n</script>"),
        ('<script src="animator.js"></script>',
         "<script>\n" + inline_js("animator.js") + "\n</script>"),
        ('<script src="model/sample-model-opt.js"></script>',
         "<script>\n" + inline_js("model/sample-model-opt.js") + "\n</script>"
         "\n<script>\nwindow.TOPO_V3_BYTES = {\n"
         "  lucide: \"" + b64_file("model/lucide-model-v3.bin") + "\",\n"
         "  phosphor: \"" + b64_file("model/phosphor-model-v3.bin") + "\",\n"
         "  heroicons: \"" + b64_file("model/heroicons-model-v3.bin") + "\"\n"
         "};\n</script>"),
    ]
    for old, new in replacements:
        assert old in html, "missing: " + old
        html = html.replace(old, new, 1)

    # Default set: sample -> lucide (full 2,410-icon v3 model).
    old_state = "set: 'sample', icon: 'heart', variant: 'outline',"
    assert old_state in html
    html = html.replace(old_state,
                        "set: 'lucide', icon: 'heart', variant: 'outline',", 1)

    html = html.replace(
        "<title>TopoIcon renderer demo — SVGIcon + animator</title>",
        "<title>TopoIcon renderer demo — standalone v3 "
        "(full Lucide + Phosphor + Heroicons)</title>", 1)

    out = os.path.join(HERE, "renderer-demo-standalone.html")
    with open(out, "w") as f:
        f.write(html)
    print("written %s (%d bytes)" % (out, len(html)))
    refs = re.findall(r'(?:src|href)="[^"]+"', html)
    print("remaining external refs:", refs or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
