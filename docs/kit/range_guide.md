# DVS CAM at the range

How to set up the club kit, use it on a shooting day, and pack it up again. The short version is on the
[quick card](quick_card.md). For installing and changing the software, see the [installation and admin guide](../guide.md).

**Safety first.** The range officer decides when it is safe. Only go down the range to place or move the base unit, the router or a camera
when the range officer has declared the range safe, and never leave anything in the line of fire.

## 1. What is in the case and the bag

![The packed case, and a camera on its foot](img/case_and_camera.jpg)

*Left, the packed case: the 6 cameras in two rows of 3; top right the antennas and the USB wifi adapter, below them the router, at the bottom the base unit and the laser distance meter. Right, a camera on its foot, as it stands in front of the card.*

| Item | How many | Where | Notes |
|---|---|---|---|
| Camera in its housing, with ball | 6 | Case | Numbered 1 to 6: camera 1 belongs to lane 1, and so on |
| Antenna for a camera | 6 | Case | Screw it on **before** switching the camera on |
| Travel router with 2 antennas | 1 | Case | |
| Laser distance meter | 1 | Case | For placing the cameras at the right distance |
| Base unit (Raspberry Pi) | 1 | Case | |
| USB wifi adapter | 1 | Case | Goes in the base unit: it makes the wifi network |
| This guide and the quick card | 1 each | Case | |
| Camera foot (with cup and ring) | 6 | Bag | |
| Battery holder for a camera, 4 × AA | 6 | Bag | Rechargeable NiMH only |
| Battery box for the router (4 × AA NiMH) | 1 | Bag | |
| Power bank for the base unit, with cable | 1 | Bag | |
| Poster with QR codes | 1 | Bag | To hang at the firing line |

Count everything when you pack up, so the next person finds the kit complete.

## 2. Before you go

- **Charge the batteries:** 4 AA batteries for every camera, 4 for the router, and the power bank of the base unit. A charge lasts 4 to 5 sessions of
  2 hours, but always start a shooting day with full batteries.
- **Only rechargeable NiMH batteries.** Never ordinary (alkaline) batteries: their voltage is too high and can break a camera.
- Bring a phone with you to check the cameras, and clean cards for every lane.

## 3. The base unit

The base unit makes the wifi network **DVSCAM** for the cameras and the phones.

1. Put the USB wifi adapter in a USB port of the base unit, if it is not in yet.
2. Where:
    - **Range up to about 50 m:** at the firing line.
    - **100 m range:** about **a third down the range** (33 m), against the side wall, **out of the line of fire**,
     as high as you can (a ledge or a chair). The power bank is a lithium battery in the range: keep it with the base
     unit in a closed box, and agree this with the range officer.
3. Connect the power bank. The red light comes on; the green light blinks while it starts up.
4. After about **1 minute** the network DVSCAM and the site are there. Meanwhile, set up the router and the cameras.

## 4. The router (only on a long range)

On a 100 m range the router passes the wifi of the base unit on, closer to the cameras. It is already set up for
this; you only switch it on. On a shorter range you can leave it in the case.

1. Screw on both antennas and point them **straight up**.
2. Put the router about **two thirds down the range** (66 m), against the side wall, **out of the line of fire**.
   Higher is better: on a ledge or a chair, not on the floor.
3. Connect it to its battery box and switch the box on, **after** the base unit. After about a minute it passes on the
   network DVSCAM.

In section 6 you check the signal; if a camera is weak, you move the router.

## 5. The cameras

Do this for every lane you use, and only when the range is safe.

**Put it together**

1. Screw the ring about **one turn** onto the cup of the foot.
2. Click the ball of the camera into the cup.
3. Screw on the antenna and point it up.
4. Connect the battery holder (4 × AA, charged). Leave it switched off.

**Place it**

- Put the camera on the floor in front of the card, about **50 cm to the left** of the middle of the lane, with the **lens 2.5 m from
  the middle of the card**. Measure it with the **laser distance meter**: hold it against the front of the camera, next
  to the lens, and aim at the middle of the card. Along the floor that is about 2.1 m, because the card hangs higher.
  The distance matters: at 3 m the photos are clearly less sharp.
- Aim the lens at the **middle of the card** and tighten the ring: the last ¾ turn clamps the ball.
- Make sure the camera cannot be knocked over, and mark its place on the floor with tape for next time.
- Light on the card from the front works best. Avoid bright light behind the card.

**Switch it on**, after the base unit and the router: a camera joins the strongest of the two when it starts. Switch on
the battery holder. After about 30 seconds the camera is connected to the wifi.

## 6. Check everything

1. On your phone, join the wifi **DVSCAM** (scan the wifi QR code on the poster). If the phone says "no internet",
   that is normal: stay connected.
2. Open the site: scan the site QR code on the poster, or type **http://192.168.0.1**.
3. The start page shows the lanes: **green** = the camera answers, **red** = it does not. Give a camera a minute
   after switching it on.
4. **Signal:** tap **Admin** at the bottom of the start page, enter the PIN, then **Signal**. Every camera shows the
   strength of its signal: *Good*, *Usable* or *Weak*. Is a camera weak? Move the router a little, or put it higher, and switch that camera off and on.
5. **Distance and sharpness:** on the Admin page, choose **Focus** for a lane and tap **Start live view**. The camera
   distance must be **green**. If not, move the camera closer or further away as the screen says, or measure again
   with the laser. The lens is already focused and fixed: do not turn it.
6. **The card:** go to the lane (start page → the lane), check the card type under *Card* (leave it on *Recognise
   automatically*), and tap **Set up card**. Check that the orange frame is on the edges of the card and tap **Save**.

Did you move a camera later? Do steps 5 and 6 again for that lane.

## 7. On the shooting day

1. Hang the poster at the firing line, so shooters can join the wifi and open the site with their phone.
2. Every shooter chooses their lane on the start page and does the rest themselves:
    - their name under **Shooter**, and **New card** after hanging up a clean card;
    - **Series done** after every series: the new holes are marked, numbered and scored;
    - **Edit holes** if a hole was missed or a mark is wrong.
3. Others follow a lane (read only) on their phone or a big screen: *Just watching?* on the start page.
4. At the end, every shooter saves their **Day report** as a PDF (at the bottom of the lane page).

The guide for shooters is on the site: **How does it work?** on the start page. For a match: **Admin** → **Match**.

## 8. Packing up

1. Start page → **Admin** → **Shut down Pi**. Wait until the green light of the base unit has stopped blinking
   (about 20 seconds), and only then disconnect the power bank. Disconnecting it earlier can damage its memory card.
2. Switch off the cameras and the router.
3. Take the antennas off and the batteries out.
4. Loosen the rings, take the cameras off their feet and put everything back in the case and the bag. Count everything.
5. At home: **charge all batteries**.

## 9. When something does not work

| Problem | What to do |
|---|---|
| The phone cannot open the site | Is the phone connected to the wifi DVSCAM? Switch off mobile data. Type `http://` in front of the address. Did the base unit have a minute to start? |
| The wifi DVSCAM is not there | Is the base unit on, with the USB wifi adapter in and a charged power bank? Give it a minute |
| Only the lanes far away are red | Is the router on, with charged batteries? Switch those cameras off and on, so they join the router |
| A lane stays red | Is the camera switched on, with charged batteries and its antenna on? Switch it off and on and wait a minute. Look at **Admin** → **Signal** |
| A lane is often red, or photos are slow | Weak signal: put the router higher or closer, with nothing between it and the cameras |
| "Tap Set up card" | The card or the camera moved: **Set up card**, then **New card** |
| Many false holes at once | Something moved: **Set up card**, then **New card** |
| A hole is missed | Add it with **Edit holes** |
| Wrong scores | Is the right card chosen under *Card*? Is the right calibre chosen? |
| The photos are not sharp | Is the camera at 2.5 m? Look at the camera distance on **Focus** |
| You do not know the PIN | Ask the person who looks after the kit |

Still stuck? Write down what you did and what you saw, and tell the person who looks after the kit.
