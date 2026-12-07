# Specifications

| File | What |
|---|---|
| `t2v_prompts_v2.json` | The 96 T2V prompts (fixed-camera nature scenes), with their category, setting and motion labels. The scored T2V panel uses 9 of them. |
| `i2v_scenes_v2.json` | The full 48-scene I2V specification: text, labels, crop geometry, the SHA-256 of each 832x480 crop, and the licence status of each image. Images are not included: 46 have no verified redistribution licence; two are Wikimedia Commons images with a recorded licence and page. |
| `i2v_public_sources.json` | The 12 public conditioning images of the scored I2V panel (8 VBench-I2V / Pexels, 4 Physics-IQ, CC BY 4.0): origin URL, licence, credit, SHA-256 of the downloaded original and of the crop, and the crop rule. |
| `field_sources.json` | The four Wikimedia Commons recordings of the sound development set: page, download link, licence, credit and SHA-256. |
| `field_confirm_sources.json` | The 18 Wikimedia Commons recordings of the sound confirmation set (new sites): title, page, file link, licence, author, length, category, the Commons SHA-1 and the SHA-256 of the scored file. Not listened to; 12 are CC BY-SA and are listed and scored only. |
| `vbench_protocol.json` | The VBench / VBench-Long / VBench-I2V protocol used for the baseline scores. |
| `entrants.json` | Every evaluated system: public checkpoint name, checkpoint SHA-256 (as recorded in the score records), frame count, denoising steps, seeds, and the MMAudio settings of the generated soundtracks. No local paths. |
| `fetch_sources.py` | Downloads the public sources from their original hosts and checks their SHA-256. |

    python specs/fetch_sources.py --what i2v field --dest sources/ --crop
    python specs/fetch_sources.py --what confirm --dest sources/     # 18 recordings, about 1.9 GB

`--crop` also rebuilds the 832x480 I2V crops and reports whether each is byte-identical to the scored image
(a different OpenCV or JPEG encoder can change the bytes without changing the picture).
