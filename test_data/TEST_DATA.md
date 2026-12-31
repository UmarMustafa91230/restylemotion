# ReStyleMotion – test data

Start the project with `start.bat`, then open http://localhost:3000.

## 1. E-mail checks

| Page | E-mail | Expected result |
|---|---|---|
| Login, Signup, Forgot password | `abubakar` | Refused: "Please enter a valid e-mail address" |
| Login, Signup, Forgot password | `name@gmail` | Refused (no .com) |
| Login, Signup, Forgot password | `name gmail.com` | Refused (no @) |
| Login, Signup, Forgot password | `a b@gmail.com` | Refused (space) |
| Login, Signup, Forgot password | `name@gmail..com` | Refused (two dots) |
| Signup | `name@this-domain-does-not-exist-98231.com` | Refused: "cannot receive e-mail" |
| Signup | an address that already has an account | Refused: "already exists" |
| Login | `nobody@gmail.com` + any password | "Invalid email or password." |
| Signup | your own real address, password of 6+ letters | A 6-digit code arrives by e-mail; wrong code refused; right code makes the account |
| Login | the same address in CAPITAL letters | Login works |

## 2. Pictures to use

| Picture | Needed |
|---|---|
| Person | One person, **head to shoes visible**, standing, arms a little away from the body, good light, at least 768 x 1024 |
| Garment | One garment, front view, plain background |
| Background | Landscape photo at eye level with **open ground at the bottom**, no people in front, at least 1280 x 720 |

Choose the correct model (Man / Woman) and write the real garment colour, for example "a white t-shirt".
A wrong colour in the text can change the colour in the video.

## 3. Advertisement prompts

Page: **Ads**. Generation: **Final · 5 s clips**, **Same start frame**, aspect 16:9.

| # | Prompt (copy) | Background | Script | Expected |
|---|---|---|---|---|
| 1 | A man is walking in front of a modern glass office building while advertising it | Auto | A | Building made from the text; he walks, talks and shows it |
| 2 | A man is advertising my shirt and tells about the building by pointing towards the building | Same (your photo) | A | Stands, talks, points at the building; shirt and logo unchanged |
| 3 | A woman is presenting our school management system | Preset: Studio | C | Talks to the viewer with hand gestures |
| 4 | A woman shows off her dress | Preset: Park | B | Poses and turns |
| 5 | A man walks, then sits on the bench, then talks on his phone | Same (your photo) | none | Steps shown in this order |
| 6 | A man is walking on the road while checking his phone | Preset: Road | none | Walks, looks at the phone, puts it away |
| 7 | A girl is dancing in a garden | Auto | none | Garden made from the text |

Prompts that must be refused: an empty prompt, `ab`, `1234 5678`.

For the best lip-sync use prompts 2 and 3: the person stands and the face is large.

### COMSATS Abbottabad advertisement (moving background)

| Setting | Value |
|---|---|
| Prompt | A man is walking on the campus while advertising the university |
| Background | **5 different**, pictures from the `bg images` folder: building, road, building, gate path, building (or **Same** with only the building) |
| Generation | Final · 5 s clips, **Moving background** |
| Aspect | 16:9 |
| Script | Welcome to COMSATS University, Abbottabad Campus. Here you study between green hills and fresh mountain air. Our campus is open, peaceful and friendly. Learn new skills, meet new friends, and build your future with us. COMSATS Abbottabad. Come and visit us. |

Expected: the real campus pictures move behind the person, and the buildings do not change.

## 4. Voice scripts

| Script | Language | Length | Text |
|---|---|---|---|
| A | English | about 13 s | Welcome to our new building. It is modern, safe and full of light. Every office has fast internet and free parking. Come and visit us today, and choose your place before it is gone. |
| B | English | about 11 s | This is our new summer shirt. It is soft, light and made for every day. Wear it at work, at college or with friends. Order yours today. |
| C | English | about 11 s | Managing a school is hard work. Our system makes it easy. Attendance, fees and results are all in one place. Try it free for one month. |
| D | Urdu | about 11 s | ہماری نئی عمارت میں خوش آمدید۔ یہاں تیز انٹرنیٹ، مفت پارکنگ اور مکمل سیکیورٹی موجود ہے۔ آج ہی تشریف لائیں اور اپنی جگہ بک کروائیں۔ |
| E | Urdu | about 8 s | یہ ہماری نئی شرٹ ہے۔ یہ نرم، ہلکی اور ہر موسم کے لیے بہترین ہے۔ آج ہی آرڈر کریں۔ |

A full video is about 23 seconds. Only clips with speech are lip-synced, so a short script is faster.

## 5. Before a lip-sync test

1. Open the LatentSync notebook in Google Colab, choose a GPU runtime and run all cells.
2. Copy the new ngrok address it prints.
3. In `restylemotion-api/.env` set `LATENTSYNC_API_URL` to that address. `LATENTSYNC_API_KEY` must be exactly the key used in the notebook.
4. Run `stop.bat`, then `start.bat`.
5. Keep the Colab tab open. The address changes every time Colab restarts, so repeat steps 2 to 4 then.

## 6. Sample results

- `sample_walking_typed_building.mp4`: prompt 1, background made only from the text.
- `sample_advertising_white_shirt.mp4`: advertising with a white shirt and an uploaded building photo.

Both have a voice-over but **no lip-sync**, because the lip-sync server was offline when they were made.
