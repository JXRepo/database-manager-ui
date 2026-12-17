# Third Party Notices

The AGPL-3.0-only declaration in [README.md](README.md#licenses) applies to the
original software code and original modifications developed for FAIR Materials
Data Platform. It does not replace the licenses of inherited code, interface
assets, or dependencies. Copyright remains with the respective rights holders.

## Django Datta Able Template

This repository was developed from
[Django Datta Able by App Generator (formerly AppSeed)](https://github.com/app-generator/django-datta-able),
using the Datta Able interface by CodedThemes.

The original repository licensing notice is preserved without changes in
[LICENSES/AppSeed-original.md](LICENSES/AppSeed-original.md). It retains the
copyright statement for AppSeed, dated 2019 to present. This notice was previously
the root `LICENSE.md` file.

Although the inherited notice is headed MIT License, it is a licensing table
with additional conditions, including restrictions on separately selling certain
templates and UI elements. It is not the standard MIT license text. The current
upstream repository's license should not be assumed to replace the historical
notice that accompanied the version used here.

These inherited materials are not relicensed by this project's AGPL declaration.
Redistribution must respect their applicable original terms as well as the terms
for project contributions. Retaining the notice is not a determination that all
bundled components are compatible with distribution solely under the AGPL.
Preserve upstream copyright and attribution notices in source files and assets.

## django-admin-datta

The dependency `django-admin-datta==1.0.17` is distributed under the MIT License.
Its license text and copyright statement are retained in
[LICENSES/django-admin-datta-MIT.md](LICENSES/django-admin-datta-MIT.md):

> Copyright (c) 2021 [App Generator](https://appseed.us)

The project source and upstream license are available in the
[django-admin-datta repository](https://github.com/app-generator/django-admin-datta).
Retain the MIT notice when copying or redistributing the applicable code or assets.

## Browser libraries and fonts

The application serves these files from [static/vendor](static/vendor).
The pinned npm archives were checked against their registry integrity digests.

| Package | Files and changes | License |
| --- | --- | --- |
| [Chart.js 4.6.3](https://www.npmjs.com/package/chart.js/v/4.6.3) | `chart.js/chart.umd.min.js`, with the source map reference removed | [MIT](LICENSES/chart.js-MIT.txt) |
| [three 0.167.1](https://www.npmjs.com/package/three/v/0.167.1) | `three/three.module.min.js` and `three/OrbitControls.js` | [MIT](LICENSES/three-MIT.txt) |
| [Open Sans 5.3.1](https://www.npmjs.com/package/@fontsource-variable/open-sans/v/5.3.1) | Fontsource variable WOFF2 files in `open-sans/files`. The CSS uses the existing Open Sans family name | [SIL Open Font License](LICENSES/open-sans-OFL.txt) |

Retain the license notices with copies. When updating a package, verify its
published archive, refresh the corresponding license and repeat browser checks
for plots, the boundary viewer and desktop text layout.

## Other Dependencies

Dependencies listed in [requirements.txt](requirements.txt), together with their
dependencies, retain their respective licenses. Consult each installed package's
license files and upstream project for the applicable terms. This document is not
a complete license inventory for all dependencies or a blanket permission to
redistribute third party materials under the AGPL.

## Uploaded Data

Uploaded datasets are not covered by the software license merely because they
are stored or exported through the platform. Dataset rights and permissions are
separate from application access settings. Check the supplied `rights` and
`rights_holder` metadata and any applicable agreements before reuse.
