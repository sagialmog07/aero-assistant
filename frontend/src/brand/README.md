# Brand

The logo, flat and as a turning 3D solid, and the loader and screen transition built from it.

| File | What it is |
|---|---|
| `AeroLoader.tsx` | The loader: the logo with a line turning around it. |
| `Logo.tsx` | The flat logo mark. Decorative unless given a label. |
| `LogoScene.tsx` | The logo as a solid that turns about its vertical axis, at the angle and time the login screen gives it. |
| `logoModel.ts` | The two faces of the 3D logo, with the orange arc on each. |
| `logoShape.ts` | The logo's geometry in one place, used by the flat SVG and the 3D model. |
| `aircraft/` | The aircraft drawings (`icons.tsx`): Orbiter 2 (tool 2C) and Orbiter 3 (tool 3B), the small plane and take-off icons, and `AircraftIcon` that picks one by tool name. |
| `brand.css` | Styles for the logo and loader. |
| `transition.css` | The animations between screens: the side-menu slide, the default fade for other links, and an aircraft zooming into its logbook. |
| `transition.ts` | `markTransition`: tells `transition.css` which of them the next screen change plays. |
