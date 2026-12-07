# Data licence

## The authors' own material: CC BY 4.0

The prompts, scene specifications, manifests, settings and score records written by the SNF-Bench++
authors (everything under `specs/` and `scores/`, except the third-party material listed below) are
licensed under the Creative Commons Attribution 4.0 International licence (CC BY 4.0,
https://creativecommons.org/licenses/by/4.0/). Please cite the paper (`CITATION.cff`) when you use them.

The code is licensed separately under the MIT licence (`LICENSE`).

## Third-party sources: their own licences

This release does **not** redistribute any third-party image, video or recording. Score records refer to
them by identifier and SHA-256, and `specs/fetch_sources.py` downloads them from their original hosts.
Each keeps its own licence:

### I2V conditioning images of the scored panel (`specs/i2v_public_sources.json`)

| Ids | Source | Licence | Credit |
|---|---|---|---|
| `pq0065`, `pq0089`, `pq0092`, `pq0140` | Physics-IQ benchmark switch frames (Motamed et al.) | CC BY 4.0 | Copyright 2024 DeepMind Technologies Limited |
| `vb161950`, `vb1236906`, `vb2683365`, `vb11117140`, `vb14357872`, `vb2385898`, `vb10462563`, `vb1165991` | VBench-I2V image suite (VBench++, Huang et al.), originally from Pexels | Pexels License (https://www.pexels.com/license/) | Pexels photographers, via VBench-I2V; attribution not required |

The text descriptions of the VBench-I2V images follow the captions of the VBench-I2V suite.

### The 48-scene I2V specification (`specs/i2v_scenes_v2.json`)

| Ids | Source | Licence | Credit |
|---|---|---|---|
| `ifp05` | Wikimedia Commons, *Snow falling in Bessborough Place, Pimlico* (geograph.org.uk 2183294) | CC BY-SA 2.0 | Paul Farmer |
| `ifp06` | Wikimedia Commons, *Snowy Transit in Brooklyn* (12294431174) | CC BY 2.0 | Metropolitan Transportation Authority of the State of New York |
| the other 46 | Stock-photo and earlier internal pools | **No verified redistribution licence.** Not distributed and not fetchable; only the text description and the hash of the crop are given. | -- |

### Real recordings: sound development set and real-footage control (`specs/field_sources.json`)

| Id | Wikimedia Commons file | Licence | Credit |
|---|---|---|---|
| `santa_rosa_island_waves` | File:Santa_Rosa_Island_Waves.webm | CC0 | Blervis (attribution not required) |
| `mount_rainier_holiday_hearth` | File:Mount_Rainier_Holiday_Hearth.webm | CC BY 3.0 | Mount Rainier National Park (U.S. National Park Service) |
| `okanagan_snowmelt` | File:Snowmelt_flowing_into_lake_at_Okanagan_Mountain_Provincial_Park.flac | CC0 | Extemporalist |
| `vojnikov_weir` | File:Vojníkov,_3._jez,_středa.ogg | Public domain | Juandev |

### Real recordings: sound confirmation set (`specs/field_confirm_sources.json`)

18 further Wikimedia Commons recordings, scored only. **12 are CC BY-SA (share-alike); like every recording
here they are not redistributed**, only listed with their source and scored. Nobody has listened to them.

| Id | Wikimedia Commons file | Licence | Credit |
|---|---|---|---|
| `cfm_apollo_beach_waves` | File:Waves waving at Apollo Beach (Canaveral National Seashore, Florida, GEDC7077).webm | CC BY 4.0 | Trougnouf |
| `cfm_barbican_pond_fountain` | File:Barbican Conservatory Sonic Release – Part F – ambience with pond fountain (fainter).wav | CC BY-SA 4.0 | AcousticSurveyArtLab |
| `cfm_bg_heavy_surf_deserted_beach` | File:Zware branding aan een verlaten strand - SoundCloud - Beeld en Geluid.ogg | CC BY-SA 3.0 | Beeld en Geluid |
| `cfm_bg_open_hearth_1980` | File:Knetteren van hout in een open haard - SoundCloud - Beeld en Geluid.ogg | CC BY-SA 3.0 | Beeld en Geluid |
| `cfm_bg_open_hearth_crackle` | File:Het knetteren van vuur in een open haard - SoundCloud - Beeld en Geluid.ogg | CC BY-SA 3.0 | Beeld en Geluid |
| `cfm_bg_waterfall_fast_brook` | File:Middelgrote waterval of een snel stromende beek - SoundCloud - Beeld en Geluid.ogg | CC BY-SA 3.0 | Beeld en Geluid |
| `cfm_bg_wood_fire_outdoor` | File:Het knetteren van een houtvuur - SoundCloud - Beeld en Geluid.ogg | CC BY-SA 3.0 | Beeld en Geluid |
| `cfm_bourne_woodland_wind` | File:Wind sounds 2020-05-10 1625.mp3 | CC BY-SA 4.0 | Robert EA Harvey |
| `cfm_brook_forest_onegoodtune` | File:Brook.ogg | CC BY-SA 3.0 | Onegoodtune |
| `cfm_forest_lawn_creek` | File:Forest lawn creek.ogg | Public domain | Dsw4 |
| `cfm_glenshaw_heavy_rain` | File:Heavy rain in Glenshaw, PA.ogg | CC BY-SA 3.0 | Sage Ross |
| `cfm_isakiv_maidens_tears_winter` | File:Водоспад Дівочі Сльози взимку (Тлумацький р-н, с. Ісаків).webm | CC BY-SA 3.0 | Gudyma s |
| `cfm_lake_okeechobee_surf` | File:Lake Okeechobee Surf in April 2016.ogg | CC BY-SA 4.0 | Andrew Migneault |
| `cfm_medium_shower_thunder` | File:Medium shower accompanied by thunders.ogg | CC BY 4.0 | CutSomeSlackenstein |
| `cfm_rain_in_tent_nl` | File:Regen in de tent - SoundCloud - luc de bruijn.ogg | CC BY 3.0 | luc de bruijn |
| `cfm_south_haven_rain_concrete` | File:Rain on Concrete during storm with thunder.wav | CC BY-SA 4.0 | Dakendzor |
| `cfm_vijlenerbos_wind_spruce` | File:Wind in sparren in het Vijlenerbos - SoundCloud - luc de bruijn.ogg | CC BY 3.0 | luc de bruijn |
| `cfm_wadden_north_sea_surf` | File:Branding op de grens van Waddenzee en Noordzee - SoundCloud - luc de bruijn.ogg | CC BY 3.0 | luc de bruijn |

Please check each Commons page for the current licence statement before reuse.

### Models, code and weights used but not included

| Item | Use | Where its terms are |
|---|---|---|
| Evaluated generators (CausVid, Self-Forcing, Infinite-Forcing, Rolling-Forcing, Reward-Forcing, Causal-Forcing, Causal-Forcing++, LongLive, Steady-Forcing, Echo-Forcing, SceneTether) and the Wan2.1 base model | Rendering the rollouts | each project's own release; checkpoints are identified by SHA-256 in `specs/entrants.json` |
| VBench / VBench-Long / VBench-I2V (revision fd18b3d) and the RAFT optical flow it ships | Baseline scores; RAFT inside the picture scorer | the VBench and RAFT repositories |
| MMAudio (large_44k_v2) | Generating the 36 soundtracks | MMAudio's weights are for non-commercial use only (CC BY-NC); for that reason the generated audio is not distributed. Score records of that audio are the authors' own measurements. |
| av-benchmark and LAION-CLAP | Prior-work audio scores | their own repositories |

If you believe something here is listed under the wrong licence, please open an issue.
