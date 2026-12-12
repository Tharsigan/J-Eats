# Campus map assets

Record of which asset belongs to which place on the illustrated campus map (`/customer/map`).

**Source:** the Google Drive folder "Images of uni" (and its "Stickers" subfolder), owned by the J-Eats account.
**Served from:** `public/images/campus-map/` in this repository, so the app loads them from its own
origin in development and production. No Drive links or credentials are used at runtime.

**Processing:** stickers were trimmed to their outline and saved as WebP (max 360 px); JPG stickers
had their flat light-grey background made transparent. Photos were centre-cropped to 16:9 and saved as
960 × 540 WebP. The base map is the original image at its full 2000 × 1414 size (WebP), never stretched.

**Names** are the ones written on the original map (`_ original university campus map..png`).
Positions are read off the same map; see `lib/campus-map/places.ts`.

## Canteens (orange)

| Map name | J-Eats vendor | Sticker (Drive) | Photo (Drive) |
| --- | --- | --- | --- |
| Open Canteen | `v_open` Open Canteen | Open Canteen Sticker.png | open-canteen-min-800x529.jpg |
| Rahula Canteen | `v_raahula` Raahula Canteen | Rahula Canteen Sticker.png | Rahula Canteen_1.jpg |
| Kale Kade Canteen | `v_aluth` Aluth Kalekade Canteen | Kala Kade Canteen Sticker.png | Kala Kade Canteen_1.jpg |
| Gym Canteen | `v_gym` Gym Canteen | Gym Canteen Sticker.png | gym-canteen-min-800x529.jpg |
| Sky Cafe | `v_sky` Sky Canteen | Science Canteen Sticker.png (shows the "SKY CAFE@FAS" sign) | sky cafe.jpg |
| Wala Canteen | `v_walla` Walla Canteen | Applied Canteen Sticker.png | Applied Canteen(Wala Canteen).jpg |
| Suziko | `v_suziko` Suziko | Susiko Sticker.png | suziko.jpg |
| Green Canteen | `v_green` Green Cafe Canteen | Green Canteen Sticker.jpg | Green Canteen_1.jpg |
| Grind Cafe | `v_grind` StartupHub Grind Cafe | Grind Cafe Interior Sticker.png | Grind Cafe.jpeg |
| Hela Bojuna | `v_hela` Hela Bojuna Canteen | **none in Drive** (orange badge shown) | hela bojuna.jpg |

"Open This Store" goes to `/customer/explore?canteen=<vendor id>`. A cafeteria that the vendors API
does not list is left off the map; admin-approved cafeterias with no map position are listed under the map.

## University buildings (blue)

| Map name | Sticker (Drive) | Photo (Drive) |
| --- | --- | --- |
| Main Gate | Main Entrance Sticker.png | university-of-sjp-new-main-entrance.jpg |
| Applied Science Building | Applied Sciences Building Sticker.png | Applied Sciences Building_1.jpg |
| Department of Zoology | Zoology Dep Sticker.png | Zoology Dep.jpg |
| Department of Chemistry | Dep of Chemistry Sticker.png | Dep of Chemistry(Applied).jpg |
| Science Auditorium | Science Auditorium Sticker.png | Science Auditorium_1(Applied).jpg |
| Department of Botany | Department of Botany Sticker.png | department of botnrey.jpeg |
| Ehala Wala | Ahela Wala Sticker.png | ehela Wala_1.jpg |
| Sumangala Building | Sumangala Sticker.jpg | Sumangala_1.jpg |
| Wimaladharma Building | Wimaladhamma Sticker.png | Wimaladhamma_1.jpg |
| Cultural Center | Cultural Centre Sticker.png | cultural cetre.png |
| Torch | Torch Sticker.jpg | Torch_1.jpg |
| Career Guidance Unit | CGU Sticker.png | CGU_1.jpg |
| Faculty of Graduate Studies | Graduate Studies Sticker.png | Graduate Studies Fac_1.jpg |
| New FMSC Building | Management New Building Sticker.jpg | Management New Building_1.jpg |
| Faculty of Management Studies and Commerce | Management Building Sticker.png | Management building_1.jpg |
| Main Library | Library Sticker.jpg | Library_1.jpg |
| Administrative Building | Administration Sticker.jpg | Administration_1.jpg |
| Hadhawila | Hadawila Sticker.png | Hadawila.jpg |
| Medical Centre | MC Sticker.png | medical center.jpg |
| Bandaranayake Hall (BASHA) | Basha Sticker.png | Basha_1.jpg |
| Upper Ground | Upper Ground Sticker.png | Upper Ground_1.jpg |
| Basketball Court | Basketball Court Sticker.png | Basketball Court_1.jpg |
| Volleyball Court | Volleyball Court Sticker.png | Volleyball Court_1.jpg |
| Tennis Court | Tennis Court Sticker.png | Tennis Court_1.jpg |
| Swimming Pool | Swimming Pool Sticker.png | Swimming Pool_1.jpg |

## Hostels (green, not clickable)

Piyarathana Hostel, Soratha Girls Hostel, Darmapala Girls Hostel. Drive has no hostel stickers or
photos, so they show as green landmark badges with their names.

## Not used (needs a decision)

| Drive file | Why |
| --- | --- |
| New Rahula Canteen Sticker.png, new-rahula-canteen-800x487.jpg, Rahula Canteen_2/_3.jpg | The map has one Rahula Canteen; the exterior sticker matches Rahula Canteen_1.jpg. |
| Applied Sticker.jpg, Applied_1/_2/_3.jpg | The sticker is the same octagonal building as the Botany sticker; Applied_3.jpg is the same photo as the Botany photo. No separate "Applied" place on the map. |
| Dental Sticker.jpg, Dental Welfare Sticker.png | "Student Welfare Branch" / dental buildings are not named on the campus map. |
| university ground.jpg | Sri Jayewardenepura Campus Ground has a photo but no sticker. |
| Extra angles (…_2.jpg, …_3.jpg) | One photo per place keeps the panels consistent. |

Places on the map with no assets in Drive (left as printed on the map): Gymnasium, Faculty of
Computing, Inner Park, Sri Jayewardenepura Campus Ground.
