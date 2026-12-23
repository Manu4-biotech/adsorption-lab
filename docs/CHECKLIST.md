# Feature checklist

**Tested** means an automated test covers it. **Built** means it works in the app and was opened in the browser, without a dedicated test of every option.

| # | Module | State | Not included |
|---|---|---|---|
| 1 | Dashboard | Tested | |
| 2 | Research projects, team, roles | Tested | Email invitations: members must register first |
| 3 | Literature library | Tested | OCR of scans; DOI lookup; highlighting on the PDF itself |
| 4 | Experiment designer, templates, designs | Tested | |
| 5 | Experimental database, import, corrections | Tested | |
| 6 | Lab notebook with history | Tested | One attached file per entry |
| 7 | Calculator, units, UV-Vis | Tested | |
| 8 | Isotherms | Tested | |
| 9 | Kinetics | Tested | Multi-stage intraparticle diffusion |
| 10 | Thermodynamics | Tested | |
| 11 | Statistics, response surface | Tested | Two-way and repeated-measures ANOVA |
| 12 | Machine learning studio | Tested | Automatic hyperparameter tuning |
| 13 | Prediction | Tested | |
| 14 | Experimental validation | Tested | |
| 15 | Characterization | Built | Instrument-specific formats; AI interpretation of images |
| 16 | Material comparison | Tested | |
| 17 | Water treatment | Tested | Competitive isotherms; fixed-bed columns |
| 18 | Cost and sustainability | Tested | Full life-cycle assessment |
| 19 | Research assistant | Tested with a simulated AI reply | Not yet run against the live AI service |
| 20 | Reports, posters, slides | Tested | AI-written discussion: those sections are left for you |
| 21 | Chemical inventory | Tested | Usage log per withdrawal |
| 22 | Research calendar | Built | Reminders by email |
| 23 | Settings, audit log, users | Tested in part | |

## Requirements from the brief

| Requirement | State |
|---|---|
| Follow an existing Figma design | No design was available. The app has its own design; its variables and components are in Figma, but its screens are not (the plan's tool limit was reached). |
| Docker | Files written and the Compose file validated. **Images not built or run.** |
| Continuous integration | Written, not yet run on GitHub |
| Supabase | Supported as the database only; sign-in and files are built in |
| Email verification and password reset | Not included |
| Independent security review | Not done. Recommended before public use |

## Tests

| Suite | Count |
|---|---|
| Backend: science, API, access control, data integrity | 138 |
| Frontend components and forms | 18 |
| Browser workflow, desktop and phone widths | 11 |
| Streamlit version, on an emulated Android phone | 7 |

The Streamlit version opens all 23 modules. Its phone tests cover the calculator, fitting, statistics, import, training, prediction, creating a validation experiment and report downloads.
