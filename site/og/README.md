# og/: the share card's source

`og-card.html` is the source of `../public/og.png`, the 1200×630 image every page
names in `og:image`. It carries no odds or polls on purpose: social sites keep
share images for days, and an old number is worse than none.

To make it again: open `og-card.html` in headless Chromium at 1200×630 (file
access on, so the font in `../public/fonts/` loads), take a screenshot, and save it
as `../public/og.png`. The PNG icons are `../public/favicon.svg` at 32 and 180 px.
