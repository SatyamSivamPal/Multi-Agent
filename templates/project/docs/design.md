# Design

Only for projects with screens. Claude fills this in during step 3 of `/start-project`.

## 1. Brief
- Who uses it, and where (phone, desktop, both):
- The main thing they do:
- Feeling it should give:
- Sites or apps the user likes or dislikes:
- Must use (logo, brand colors, dark mode):

## 2. Colors
| Token | Light | Dark | Used for |
|---|---|---|---|

## 3. Fonts
| Token | Font, size, weight | Used for |
|---|---|---|

## 4. Spacing, corners and shadows

## 5. Components
(Buttons, inputs, cards, menus: how each looks, and when to use it.)

## 6. Motion

## 7. States every screen must cover
- [ ] Normal, with real-looking content
- [ ] Loading
- [ ] Empty: says what to do next
- [ ] Error: says what went wrong and how to fix it
- [ ] Success: confirms what happened
- [ ] Hover, keyboard focus, pressed and disabled, for every control
- [ ] Very long text, very many items, and missing data
- [ ] Offline or slow connection, if it uses a network

## 8. Accessibility rules
These win over any style choice.
- Text contrast is at least 4.5:1, or 3:1 for large text, icons and control borders.
- Everything works with the keyboard alone, in a sensible order, with a visible focus.
- Color is never the only sign of meaning.
- Every input has a visible label, and its error message is linked to it.
- Images have alt text, and icon-only buttons have a name.
- Touch targets are at least 44 by 44 px.
- The page still works at 200% zoom and at 320 px wide.
- Motion is reduced when the user's system asks for it.

## 9. Checklist before a screen is done
- [ ] Uses only tokens from sections 2 to 4, with no one-off colors or sizes
- [ ] Every state in section 7 that applies was seen, not assumed
- [ ] Section 8 was checked, with contrast measured
- [ ] Looks right on a phone, a tablet and a desktop
- [ ] Light and dark both work, if the project has both
- [ ] The wording is short and plain, with no placeholder text left
- [ ] No errors in the console
