# ERPNext Color Modeling for a Marker Manufacturer

For your use case, **Color should not be modeled as free text or only as a simple dropdown**.

You have two distinct requirements:

1. A part must select exactly one color from an approved list.
2. Each color has its own data and attributes.

That means **Color should be its own master record (custom DocType)**, and each Item should link to it.

## 1. Create a Color Master

A clean structure could look like this:

```text
Color Master
------------
Color Code        BLK
Color Name        Black
Display Color     #101010
Pantone           Black C
Lab L*            12.4
Lab a*            0.3
Lab b*           -0.8
Ink Family        Permanent
Status            Active
Notes             ...
```

Then customize the ERPNext **Item** DocType and add:

```text
Color
Field Type: Link
Options: Color Master
Mandatory: Yes   ← for item groups that require color
```

A Frappe `Link` field points to an actual master record rather than arbitrary text. This prevents users from creating unofficial names like `Bluish Red` unless that color exists in the approved Color Master.

This is much better than a `Select` field because the Color record can carry as many properties as you need.

---

## 2. Decide Whether Color Defines a Separate SKU

Suppose you manufacture the same marker barrel in:

```text
Black
Blue
Red
Green
Yellow
```

If each colored barrel is separately stocked, purchased, manufactured, costed, or used in BOMs, then **each color should normally be a separate ERPNext Item**.

For example:

```text
Template:
CMP-BRL-001
Marker Barrel

Variants:
CMP-BRL-001-BLK   Marker Barrel - Black
CMP-BRL-001-BLU   Marker Barrel - Blue
CMP-BRL-001-RED   Marker Barrel - Red
CMP-BRL-001-GRN   Marker Barrel - Green
```

ERPNext's native **Item Attribute / Item Variant** mechanism is well suited to this.

Example:

```text
Item Template
   Marker Barrel
        |
        +--- Color = Black → Item A
        +--- Color = Blue  → Item B
        +--- Color = Red   → Item C
```

However, ERPNext Item Attribute values are relatively simple. They work well for:

```text
Color
  Black / BLK
  Blue  / BLU
  Red   / RED
```

but not for richer color data such as:

```text
Color: Ocean Blue
Code: BLU-017
Hex: #164A72
Pantone: 5405 C
L*: 31.17
a*: -5.23
b*: -18.62
Pigment Family: PB15:3
Customer Equivalent: ABC Blue 42
Approved: Yes
```

---

## 3. Recommended Hybrid Design

For your factory, use **both**:

- a custom Color Specification master as the source of truth;
- ERPNext's Color Item Attribute when you need variants.

Example:

```text
                 COLOR MASTER
                 ─────────────
                 BLK-001 Black
                 BLU-014 Royal Blue
                 RED-006 Signal Red
                      │
                      │ Link
                      ▼
                     ITEM
               CMP-BRL-001-BLU
                      │
                      │
             Variant Attribute
               Color = BLU-014
```

The **Color Master is the source of truth**.

The ERPNext Item Attribute is used to generate and manage stockable variants.

---

## 4. Suggested Custom DocType

Use a name such as:

```text
Color Specification
```

This avoids confusion with Frappe's built-in `Color` field type.

Suggested fields:

| Field | Type | Example |
|---|---|---|
| Color Code | Data / document name | BLU-014 |
| Color Name | Data | Royal Blue |
| Short Code | Data | RBL |
| Display Color | Color | #174D78 |
| Pantone | Data | 5405 C |
| L* | Float | 31.17 |
| a* | Float | -5.23 |
| b* | Float | -18.62 |
| Color Family | Link / Select | Blue |
| Ink Formula | Link | INK-FRM-014 |
| Active | Check | Yes |
| Customer-specific? | Check | No |

Then add fields to Item such as:

```text
custom_color_specification
    Type: Link
    Options: Color Specification

custom_color_code
    Type: Read Only
    Fetch From:
    custom_color_specification.color_code

custom_color_family
    Type: Read Only
    Fetch From:
    custom_color_specification.color_family
```

Using `Fetch From`, ERPNext can automatically pull related values from the selected Color Specification.

---

## 5. Do Not Make Color Mandatory for Every Item

Some items logically need a color; others do not.

Example:

```text
Solvent              → no color
Resin                → possibly no color
Shipping carton      → maybe no color
Black marker barrel  → color required
Black cap            → color required
Blue finished marker → color required
Ink                  → definitely color/spec required
```

A good design is to control this by Item Group or another classification.

Example:

```text
Item Group: Marker Barrel
Color Required = Yes

Item Group: Marker Cap
Color Required = Yes

Item Group: Ink
Color Required = Yes

Item Group: Solvent
Color Required = No
```

Then add validation:

```text
if Item Group requires color:
    Item.Color must not be blank
```

This can be implemented with a small ERPNext/Frappe customization, such as a Server Script or custom app.

---

## 6. Restrict Which Colors a Part Family Can Use

If some parts are available only in certain approved colors, model that explicitly.

Example:

```text
PART FAMILY: Permanent Marker Barrel

Allowed Colors:
    BLK-001
    RED-001
    BLU-004
    GRN-003
```

This is better than allowing every part to choose from every color in the Color Master.

A possible structure:

```text
Color Specification
┌─────────┬─────────────────┐
│ BLK-001 │ Standard Black  │
│ BLU-004 │ Royal Blue      │
│ RED-001 │ Standard Red    │
└─────────┴─────────────────┘
             ▲
             │ allowed
             │
Part Family
"Marker Barrel 15mm"
             │
             ├──── available in BLK-001
             ├──── available in BLU-004
             └──── available in RED-001
                         │
                         ▼
                    Actual Item
               BRL-15-BLU-004
```

The Color Link on Item can then be filtered so users only see colors valid for that part family.

---

## 7. Keep Detailed Color Information Out of the Part Number

Avoid part numbers like:

```text
BRL-PANTONE-5405C-L31-A5-B18-BLUE
```

Color specifications may change, and names or Pantone equivalents can be revised.

Prefer a stable code:

```text
CMP-BRL-001-BLU014
```

where:

```text
BLU014
   ↓
Color Specification BLU-014
   ↓
Royal Blue
Pantone 5405 C
LAB ...
etc.
```

This keeps the part number stable while the Color Specification record contains the detailed technical data.

---

## 8. Recommended Overall Architecture

```text
                    COLOR SPECIFICATION
                    BLU-014 Royal Blue
                    • Pantone
                    • LAB
                    • Hex
                    • Ink family
                    • approvals
                           │
             ┌─────────────┴───────────────┐
             │                             │
         Item Variant                 Ink Formula
       Barrel - BLU014                INK-BLU014
       Cap - BLU014                        │
       Plug - BLU014                       │
             │                             │
             └─────────────┬───────────────┘
                           ↓
                    FINISHED MARKER
                    PM-001-BLU014
                           │
                           ↓
                           BOM
```

This structure should be established **before mass-creating part numbers or BOMs**.

---

## 9. Consider Different Types of Color

For a marker manufacturer, one additional distinction may matter:

- **Material Color** — color of molded plastic parts such as barrels, caps, and plugs.
- **Ink Color Specification** — technical color of the ink.
- **Product Color** — the commercial/marketing color shown to customers.

These may often match, but not always.

If they are meaningfully different in your factory, do not use one generic `Color` field everywhere.

You can either:

1. use separate fields that all link to the same `Color Specification` master, or
2. create separate masters if plastic color, ink color, and product color require materially different attributes.

This decision is important because it will affect your Item structure, variant strategy, and BOM design later.
