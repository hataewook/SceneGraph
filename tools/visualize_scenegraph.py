"""Interactive scene graph visualizer.

Usage:
    python tools/visualize_scenegraph.py [SCENE_JSON] [--host HOST] [--port PORT]

Opens a local web app that renders a SceneGraph JSON document as an
interactive graph. Edges are color-coded per graph layer
(geometry / functional / semantic / affordance) and clicking a node or edge
shows its full properties in the side panel.

The input shape matches examples/room.scenegraph.json and the JSON Schema in
schema/scenegraph.schema.json. Protobuf-JSON output (e.g. from
examples/python/build_room.py) also works, since the visualizer just renders
whatever nodes/edges/properties it finds.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import dash
import dash_cytoscape as cyto
from dash import Input, Output, dcc, html


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCENE = ROOT / "examples" / "room.scenegraph.json"

LAYER_COLORS = {
    "geometry": "#3b82f6",
    "functional": "#f59e0b",
    "semantic": "#10b981",
    "affordance": "#a855f7",
}

NODE_SHAPES = {
    "scene": "round-rectangle",
    "object": "ellipse",
    "part": "triangle",
    "region": "diamond",
}


def _normalize_layer(value: Any) -> Any:
    if isinstance(value, str) and value.startswith("LAYER_"):
        return value[len("LAYER_"):].lower()
    return value


def load_scene(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fp:
        scene = json.load(fp)

    # Proto-JSON encodes the Layer enum as constant names (LAYER_GEOMETRY).
    # Hand-written JSON uses short names (geometry). Normalize to the short
    # form so the rest of the visualizer can treat both shapes identically.
    for node in scene.get("nodes", []):
        layers = node.get("layers")
        if isinstance(layers, list):
            node["layers"] = [_normalize_layer(layer) for layer in layers]
    for edge in scene.get("edges", []):
        if "layer" in edge:
            edge["layer"] = _normalize_layer(edge["layer"])
    return scene


def to_elements(scene: dict[str, Any]) -> list[dict[str, Any]]:
    elements: list[dict[str, Any]] = []
    for node in scene.get("nodes", []):
        node_id = node["id"]
        name = node.get("name", node_id)
        type_ = node.get("type", "")
        elements.append(
            {
                "data": {
                    "id": node_id,
                    "label": f"{name}\n({type_})" if type_ else name,
                    "kind": "node",
                    "type": type_,
                    "raw": node,
                },
            }
        )

    for edge in scene.get("edges", []):
        layer = edge.get("layer", "")
        elements.append(
            {
                "data": {
                    "id": edge["id"],
                    "source": edge["source"],
                    "target": edge["target"],
                    "label": edge.get("type", ""),
                    "layer": layer,
                    "kind": "edge",
                    "raw": edge,
                },
                "classes": f"layer-{layer}" if layer else "",
            }
        )

    return elements


def stylesheet() -> list[dict[str, Any]]:
    sheet: list[dict[str, Any]] = [
        {
            "selector": "node",
            "style": {
                "background-color": "#1f2937",
                "label": "data(label)",
                "color": "#f9fafb",
                "text-valign": "center",
                "text-halign": "center",
                "text-wrap": "wrap",
                "text-max-width": "110px",
                "font-size": "11px",
                "width": "78px",
                "height": "78px",
                "border-width": 2,
                "border-color": "#4b5563",
            },
        },
        {
            "selector": "node:selected",
            "style": {"border-color": "#fbbf24", "border-width": 4},
        },
        {
            "selector": "edge",
            "style": {
                "curve-style": "bezier",
                "target-arrow-shape": "triangle",
                "label": "data(label)",
                "font-size": "10px",
                "color": "#d1d5db",
                "text-background-color": "#0f172a",
                "text-background-opacity": 0.9,
                "text-background-padding": "2px",
                "width": 2,
            },
        },
        {"selector": "edge:selected", "style": {"width": 4}},
    ]
    for node_type, shape in NODE_SHAPES.items():
        sheet.append(
            {"selector": f'node[type = "{node_type}"]', "style": {"shape": shape}}
        )
    for layer, color in LAYER_COLORS.items():
        sheet.append(
            {
                "selector": f"edge.layer-{layer}",
                "style": {"line-color": color, "target-arrow-color": color},
            }
        )
    return sheet


def render_value(value: Any) -> Any:
    if isinstance(value, dict):
        if not value:
            return html.Span("{}", className="empty")
        return html.Ul(
            [
                html.Li(
                    [html.Span(f"{key}: ", className="key"), render_value(child)]
                )
                for key, child in value.items()
            ]
        )
    if isinstance(value, list):
        if not value:
            return html.Span("[]", className="empty")
        return html.Ul([html.Li(render_value(item)) for item in value])
    if isinstance(value, bool):
        return html.Span(str(value).lower(), className="bool")
    if isinstance(value, (int, float)):
        return html.Span(str(value), className="number")
    if value is None:
        return html.Span("null", className="null")
    return html.Span(str(value), className="string")


def kv_row(key: str, value: str) -> Any:
    return html.Div(
        className="kv",
        children=[html.Span(key, className="kv-key"), html.Code(value)],
    )


def details_panel(scene: dict[str, Any], element: dict[str, Any] | None) -> Any:
    if element is None:
        metadata = scene.get("metadata", {})
        return html.Div(
            [
                html.H3(metadata.get("name", "Scene")),
                html.P(
                    metadata.get("description", ""),
                    className="description",
                ),
                html.H4("Metadata"),
                html.Div(render_value(metadata), className="json-tree"),
                html.H4("Layers"),
                html.Div(render_value(scene.get("layers", {})), className="json-tree"),
                html.P(
                    "Click a node or edge to inspect its properties.",
                    className="hint",
                ),
            ]
        )

    kind = element.get("kind")
    raw = element.get("raw", {})
    if kind == "node":
        return html.Div(
            [
                html.H3(raw.get("name", raw.get("id", "Node"))),
                kv_row("id", raw.get("id", "")),
                kv_row("type", raw.get("type", "")),
                kv_row("layers", ", ".join(raw.get("layers", [])) or "—"),
                html.H4("Properties"),
                html.Div(
                    render_value(raw.get("properties", {})), className="json-tree"
                ),
            ]
        )

    return html.Div(
        [
            html.H3(f"{raw.get('type', 'edge')} edge"),
            kv_row("id", raw.get("id", "")),
            kv_row("source", raw.get("source", "")),
            kv_row("target", raw.get("target", "")),
            kv_row("layer", raw.get("layer", "")),
            html.H4("Properties"),
            html.Div(
                render_value(raw.get("properties", {})), className="json-tree"
            ),
        ]
    )


STYLES = """
body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #0b1220; color: #f9fafb; }
.app { display: grid; grid-template-columns: 1fr 380px; height: 100vh; }
.graph-pane { display: flex; flex-direction: column; min-width: 0; }
.legend { display: flex; flex-wrap: wrap; align-items: center; gap: 14px; padding: 10px 16px; background: #111827; border-bottom: 1px solid #1f2937; font-size: 12px; }
.legend strong { font-size: 13px; }
.legend .swatch { display: inline-block; width: 12px; height: 12px; border-radius: 2px; margin-right: 6px; vertical-align: middle; }
.legend .item { color: #d1d5db; }
.legend .toolbar { margin-left: auto; display: flex; align-items: center; gap: 6px; color: #9ca3af; }
.legend .toolbar label { margin-right: 8px; font-size: 12px; }
.sidebar { background: #111827; border-left: 1px solid #1f2937; padding: 18px 22px; overflow-y: auto; }
.sidebar h3 { margin: 0 0 6px; font-size: 18px; }
.sidebar h4 { margin: 20px 0 6px; font-size: 11px; text-transform: uppercase; letter-spacing: 0.08em; color: #9ca3af; }
.sidebar .description { color: #9ca3af; font-size: 13px; margin: 0 0 8px; }
.sidebar code { background: #1f2937; padding: 1px 6px; border-radius: 4px; font-size: 12px; color: #e5e7eb; word-break: break-all; }
.sidebar .kv { display: flex; gap: 8px; align-items: baseline; margin: 4px 0; font-size: 12px; }
.sidebar .kv-key { color: #9ca3af; min-width: 56px; }
.json-tree ul { margin: 4px 0 4px 6px; padding-left: 12px; list-style: none; border-left: 1px dashed #374151; }
.json-tree li { margin: 2px 0; font-size: 12.5px; line-height: 1.45; }
.json-tree .key { color: #93c5fd; }
.json-tree .number { color: #fbbf24; }
.json-tree .bool { color: #f472b6; }
.json-tree .null { color: #6b7280; font-style: italic; }
.json-tree .string { color: #e5e7eb; }
.json-tree .empty { color: #6b7280; font-style: italic; }
.hint { color: #6b7280; font-size: 12px; margin-top: 18px; }
"""


def legend_bar(scene_label: str) -> Any:
    items: list[Any] = [html.Strong(scene_label)]
    for layer, color in LAYER_COLORS.items():
        items.append(
            html.Span(
                className="item",
                children=[
                    html.Span(className="swatch", style={"background": color}),
                    layer,
                ],
            )
        )
    items.append(
        html.Div(
            className="toolbar",
            children=[
                html.Label("Layers:"),
                dcc.Checklist(
                    id="layer-filter",
                    options=[{"label": layer, "value": layer} for layer in LAYER_COLORS],
                    value=list(LAYER_COLORS),
                    inline=True,
                    inputStyle={"marginRight": "4px", "marginLeft": "8px"},
                ),
            ],
        )
    )
    return html.Div(className="legend", children=items)


def build_app(scene_path: Path) -> dash.Dash:
    scene = load_scene(scene_path)
    elements = to_elements(scene)

    app = dash.Dash(__name__, title=f"SceneGraph — {scene_path.name}")
    app.index_string = (
        "<!DOCTYPE html>\n<html>\n<head>\n"
        "  {%metas%}\n  <title>{%title%}</title>\n  {%favicon%}\n  {%css%}\n"
        f"  <style>{STYLES}</style>\n"
        "</head>\n<body>\n  {%app_entry%}\n"
        "  <footer>{%config%}{%scripts%}{%renderer%}</footer>\n"
        "</body>\n</html>"
    )

    app.layout = html.Div(
        className="app",
        children=[
            html.Div(
                className="graph-pane",
                children=[
                    legend_bar(scene_path.name),
                    cyto.Cytoscape(
                        id="cy",
                        layout={
                            "name": "cose",
                            "animate": False,
                            "nodeRepulsion": 12000,
                            "idealEdgeLength": 110,
                        },
                        style={"flex": "1", "minHeight": "0", "background": "#0b1220"},
                        elements=elements,
                        stylesheet=stylesheet(),
                    ),
                ],
            ),
            html.Div(
                id="sidebar",
                className="sidebar",
                children=details_panel(scene, None),
            ),
        ],
    )

    @app.callback(Output("cy", "elements"), Input("layer-filter", "value"))
    def filter_layers(active: list[str]) -> list[dict[str, Any]]:
        active_set = set(active or [])
        result: list[dict[str, Any]] = []
        for el in elements:
            if el["data"].get("kind") == "edge":
                if el["data"].get("layer") in active_set:
                    result.append(el)
            else:
                result.append(el)
        return result

    @app.callback(
        Output("sidebar", "children"),
        Input("cy", "tapNodeData"),
        Input("cy", "tapEdgeData"),
    )
    def update_sidebar(node_data: dict[str, Any] | None, edge_data: dict[str, Any] | None) -> Any:
        triggered = dash.callback_context.triggered
        if not triggered:
            return details_panel(scene, None)
        prop_id = triggered[0]["prop_id"]
        if prop_id.endswith("tapNodeData") and node_data:
            return details_panel(scene, node_data)
        if prop_id.endswith("tapEdgeData") and edge_data:
            return details_panel(scene, edge_data)
        return details_panel(scene, None)

    return app


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "scene",
        nargs="?",
        type=Path,
        default=DEFAULT_SCENE,
        help="Path to a SceneGraph JSON document (default: examples/room.scenegraph.json).",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8050)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    if not args.scene.exists():
        raise SystemExit(f"Scene file not found: {args.scene}")

    app = build_app(args.scene)
    print(f"Visualizing {args.scene}")
    print(f"Open http://{args.host}:{args.port}")
    app.run(host=args.host, port=args.port, debug=args.debug)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
