"""Ready plans for kinds of building: a starting point, not a limit. An AI (or a script) can build one as it
is, or copy its masses and features and change them: other sizes, another style, more rooms, a wing.
"""
from __future__ import annotations

PRESETS: dict[str, dict] = {
    "cottage": {
        "description": "a one-storey cottage, living room and bedroom, with a flower garden and a woodpile",
        "style": "oak",
        "masses": [{"id": "main", "width": 9, "depth": 7, "rooms": [["living", "bedroom"]]}],
        "features": [{"type": "garden", "attach_to": "main", "side": "east", "width": 5, "depth": 7},
                     {"type": "woodpile", "attach_to": "main", "side": "west", "width": 2, "depth": 4}],
    },
    "farm": {
        "description": "a farmhouse with a lean-to kitchen, a barn with a double door, wheat and carrot fields, "
                      "an animal pen, a well and a haystack",
        "style": "spruce",
        "masses": [
            {"id": "house", "width": 9, "depth": 7, "storeys": 2, "rooms": ["living", "bedroom"]},
            {"id": "kitchen", "attach_to": "house", "side": "east", "width": 5, "depth": 5, "roof": "lean_to",
             "rooms": ["kitchen"], "walls": "timber"},
            {"id": "barn", "x": -2, "z": -16, "width": 13, "depth": 9, "storeys": 1, "style": "barn",
             "ridge": "x", "door": "south", "door_width": 2, "rooms": [["barn", "stable"]], "chimney": None},
        ],
        "features": [
            {"type": "field", "id": "wheat", "attach_to": "house", "side": "west", "gap": 3, "width": 11,
             "depth": 9, "crop": "wheat"},
            {"type": "field", "id": "carrots", "attach_to": "wheat", "side": "south", "gap": 1, "width": 11,
             "depth": 7, "crop": "carrots"},
            {"type": "pen", "id": "pen", "attach_to": "barn", "side": "east", "gap": 2, "width": 8, "depth": 9},
            {"type": "well", "attach_to": "kitchen", "side": "south", "gap": 3},
            {"type": "haystack", "attach_to": "barn", "side": "west", "gap": 2},
        ],
    },
    "bakery": {
        "description": "a two-storey bakery: shop and bake room downstairs, the baker's rooms above, a lean-to "
                      "flour store, firewood",
        "style": "dark_oak",
        "masses": [
            {"id": "bakery", "width": 11, "depth": 7, "storeys": 2, "door_width": 2,
             "rooms": [["shop", "bakery"], ["bedroom", "living"]]},
            {"id": "store", "attach_to": "bakery", "side": "west", "width": 5, "depth": 5, "roof": "lean_to",
             "rooms": ["storage"]},
        ],
        "features": [{"type": "woodpile", "attach_to": "bakery", "side": "north", "width": 5, "depth": 2},
                     {"type": "haystack", "attach_to": "bakery", "side": "east", "gap": 3}],
    },
    "smithy": {
        "description": "a stone smithy with a workshop and a store, a lean-to over the woodpile side",
        "style": "stone",
        "masses": [
            {"id": "smithy", "width": 11, "depth": 7, "rooms": [["workshop", "storage"]], "door_width": 2,
             "chimney": "east"},
            {"id": "lean", "attach_to": "smithy", "side": "north", "width": 7, "depth": 4, "roof": "lean_to",
             "walls": "timber", "rooms": ["storage"]},
        ],
        "features": [{"type": "woodpile", "attach_to": "smithy", "side": "west", "width": 2, "depth": 5}],
    },
    "townhouse": {
        "description": "a three-storey brick town house: kitchen and dining room, a library, bedrooms",
        "style": "brick",
        "masses": [{"id": "main", "width": 11, "depth": 9, "storeys": 3,
                    "rooms": [["kitchen", "dining"], ["library", "living"], ["bedroom", "bedroom"]]}],
        "features": [],
    },
    "tavern": {
        "description": "a big timber tavern: the tap room downstairs, guest rooms above, a cellar store",
        "style": "spruce",
        "masses": [
            {"id": "tavern", "width": 13, "depth": 9, "storeys": 2, "door_width": 2,
             "rooms": ["tavern", ["bedroom", "bedroom", "bedroom"]]},
            {"id": "store", "attach_to": "tavern", "side": "east", "width": 5, "depth": 7, "rooms": ["storage"]},
        ],
        "features": [{"type": "well", "attach_to": "tavern", "side": "west", "gap": 3}],
    },
    "desert_house": {
        "description": "a flat-roofed desert house with a lower side wing and a walled garden",
        "style": "desert",
        "masses": [
            {"id": "main", "width": 9, "depth": 9, "storeys": 2, "rooms": [["kitchen", "living"], "bedroom"]},
            {"id": "wing", "attach_to": "main", "side": "east", "width": 7, "depth": 7, "rooms": ["storage"]},
        ],
        "features": [{"type": "garden", "attach_to": "main", "side": "west", "width": 6, "depth": 7}],
    },
    "villa": {
        "description": "a Mediterranean villa: a two-storey hipped main house with a one-storey wing",
        "style": "mediterranean",
        "masses": [
            {"id": "main", "width": 11, "depth": 9, "storeys": 2, "rooms": [["living", "dining"], ["bedroom", "library"]]},
            {"id": "wing", "attach_to": "main", "side": "east", "align": "end", "width": 7, "depth": 7,
             "rooms": ["kitchen"]},
        ],
        "features": [{"type": "garden", "attach_to": "main", "side": "west", "width": 7, "depth": 9},
                     {"type": "well", "attach_to": "wing", "side": "north", "gap": 2}],
    },
    "log_cabin": {
        "description": "a log cabin in the woods with a lean-to woodshed and a vegetable patch",
        "style": "log_cabin",
        "masses": [
            {"id": "cabin", "width": 9, "depth": 7, "rooms": [["living", "bedroom"]]},
            {"id": "shed", "attach_to": "cabin", "side": "west", "width": 4, "depth": 5, "roof": "lean_to",
             "rooms": ["storage"]},
        ],
        "features": [{"type": "field", "attach_to": "cabin", "side": "east", "gap": 3, "width": 7, "depth": 7,
                      "crop": "potatoes"},
                     {"type": "woodpile", "attach_to": "cabin", "side": "north", "width": 5, "depth": 2}],
    },
}
