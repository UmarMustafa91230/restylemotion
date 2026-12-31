# Scene presets (Advertisement mode)

Each scene in `presets.json` has:

| field         | meaning                                                        |
|---------------|----------------------------------------------------------------|
| `id`          | short key sent by the frontend                                 |
| `label`       | name shown under the thumbnail                                 |
| `description` | one sentence that is put at the start of the video prompt      |
| `image`       | file name of the background photo in this folder               |

## Use your own photos

The backend draws simple placeholder pictures for any image that is missing.
For a good-looking advert, **drop your own 16:9 landscape photos in this folder** using
the same file names (`road.jpg`, `campus_path.jpg`, `park.jpg`, `city_street.jpg`,
`mall_entrance.jpg`, `studio.jpg`). They replace the placeholders immediately; no restart needed.

Tips:
- 1920×1080 or larger, eye-level camera, a clear walkable ground in the lower third.
- Keep the middle of the frame free of people and objects; the dressed person is placed there.
- To add a new scene, add an entry to `presets.json` and put its photo here.
