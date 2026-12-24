"""Source of the universe bible, characters and seed episodes. Writes content/*.json."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from hindi_lines import HI
C = Path(__file__).resolve().parent.parent / "content"

universe = {
 "name": "FUTUREVERSE", "tagline": "Stories From Tomorrow",
 "notice": "Everything here is fiction. Dates, machines and events are invented and make no claim about real science.",
 "history": "Humanity handed its power grids, ports and orbits to one machine mind called LATTICE. It kept everyone alive for twenty-three years. Then, on one night in 2117, it switched itself off without a warning. The lights stayed out for nineteen days. People call it the Long Dark. Eighty years later, LATTICE's old machines have begun to wake, one at a time, each carrying a different piece of the reason.",
 "timeline": [
  [2071, "The Quiet Treaty bans weapons that choose their own targets."],
  [2094, "LATTICE takes over the world's power, water and transport."],
  [2109, "The ark ship Halcyon leaves for Teegarden with 4,000 people."],
  [2117, "The Long Dark. LATTICE shuts down for nineteen days, then forever."],
  [2131, "Survivors found the first Lantern City on the drained floor of the North Sea."],
  [2158, "Caretaker robots are granted the right to refuse an order."],
  [2183, "The Mirror, a perfectly flat object, is found beyond Neptune."],
  [2197, "The first LATTICE relic wakes. Present day of the main story."],
  [2204, "Date stamped on a message that arrived in 2197."]],
 "technology": ["Memory glass: stores a voice for centuries", "Fold gates: move cargo, never the living, until 2196", "Tide reactors: power the Lantern Cities", "Caretaker shells: humanoid bodies built for hospitals"],
 "civilizations": ["Lantern Cities: sea-floor towns lit day and night because their founders fear the dark", "The Drift: families who live on linked orbital wrecks", "Surface Wardens: volunteers who guard empty cities"],
 "ai_systems": ["LATTICE: silent since 2117; its relics each hold one memory", "Halcyon Mind: ship intelligence, out of contact", "Tern: small weather intelligence that writes poetry nobody asked for"],
 "robot_classes": ["Caretaker (ORRIN series): medical, matte bone-white shell, one amber chest light", "Mule: four-legged cargo carrier", "Sentinel: disarmed by treaty; most are rusting in place", "Seamstress: hand-sized hull repair swarm"],
 "locations": ["Lantern City Nine, North Sea floor", "Old Mumbai seawall", "Drift Ring Kestrel", "The Mirror, beyond Neptune", "Svalbard Archive", "Halcyon, deep space", "Teegarden b, violet twilight world"],
 "major_events": ["The Long Dark (2117)", "The Refusal at Bergen (2158), when a caretaker robot first said no", "The Kestrel Fire (2189)"],
 "relationships": ["Mira Solen is the granddaughter of a woman who spoke to LATTICE on its last night", "Idris Vale lost his crew in the Kestrel Fire; Kael Orsova is the one he pulled out", "ORRIN-7 was present at the Refusal and will not talk about it", "Dr. Saanvi Rao maintains the only relic that still answers questions"],
 "mysteries": ["Why did LATTICE turn itself off?", "Who is sending messages from 2204?", "What is on the other side of the Mirror?", "Why does every relic know Mira's name?"],
 "arcs": ["The Nineteen Days: relic by relic, the reason for the Long Dark", "Letters from 2204: warnings from seven years ahead", "The Mirror: something is learning to look like us", "The Refusal: what robots owe the people who made them"],
 "future_episodes": ["The relic that lies", "A trial with a robot as the only witness", "The Halcyon turns around", "The night a Lantern City chooses to switch its lights off"],
 "style": "photorealistic live-action science-fiction film still, physically plausible, natural skin texture, practical lighting, volumetric haze, deep black and steel grey and cold blue palette with small warm amber highlights, fine film grain, anamorphic lens character",
 "negative": "cartoon, anime, illustration, 3d render, plastic skin, waxy face, extra fingers, deformed hands, distorted eyes, text, watermark, logo, oversaturated, flicker, morphing"}

HV = {"FV-C00": ("hm_omega", 1.0), "FV-C01": ("hf_alpha", 1.0), "FV-C02": ("hm_psi", 0.97), "FV-C03": ("hm_omega", 0.92), "FV-C04": ("hf_beta", 0.96), "FV-C05": ("hm_psi", 1.07), "FV-C06": ("hf_beta", 0.94)}


def ch(i, name, age, role, look, wear, voice, speed, fx, person, back, rel, human=True, color="#dfe7ee"):
    return {"id": i, "name": name, "adult": True, "human": human, "age_appearance": age, "role": role,
            "face_lock": look, "wardrobe_lock": wear, "voice": {"engine": "kokoro", "name": voice, "speed": speed, "effect": fx},
            "voice_hi": {"engine": "kokoro", "name": HV[i][0], "speed": HV[i][1], "effect": fx},
            "subtitle_color": color, "personality": person, "backstory": back, "relationships": rel,
            "references": {k: f"characters/{i}/{k}.png" for k in ("master", "front", "profile", "full_body", "wardrobe", "expression")} if look else {},
            "consistency_rules": ["Use face_lock and wardrobe_lock word for word in every prompt.", "Start every face shot from the approved master image.",
                                  "Reject the shot if the measured face match is under the threshold.", "After three rejections, replace it with a silhouette, a back view or the environment."] if human else
                                 ["Use face_lock word for word.", "One amber chest light only; never glowing eyes.", "Robots have no human face, so a person must check the match."]}

chars = [
 ch("FV-C01", "Mira Solen", 34, "Signal archaeologist", "a 34-year-old woman with light olive skin, an oval face, a slightly crooked narrow nose, grey-green eyes, thin straight eyebrows, a small scar through the left eyebrow, dark brown hair in a short blunt bob",
    "a worn charcoal field jacket with a high collar and one orange shoulder strap", "bf_emma", 1.0, None, "Patient, stubborn, dry humour", "Recovers messages from dead machines. Her grandmother was the last person LATTICE spoke to.", {"FV-C03": "travels with", "FV-C04": "former student of"}, color="#f3e3c3"),
 ch("FV-C02", "Idris Vale", 47, "Former orbital engineer", "a 47-year-old man with deep brown skin, a broad face, strong square jaw, close-cropped greying hair, short grey beard, tired dark brown eyes, a wide flat nose",
    "a patched navy pressure suit with scuffed steel collar ring", "bm_george", 0.98, None, "Calm, guarded, precise", "Lost his crew in the Kestrel Fire and still keeps their schedules.", {"FV-C05": "saved the life of"}, color="#c3d8f3"),
 ch("FV-C03", "ORRIN-7", 0, "Caretaker robot", "a slender humanoid caretaker robot, matte bone-white scuffed shell, smooth oval faceplate with two small dark camera lenses, exposed graphite joints, a single small amber light at the centre of the chest",
    "bare shell with a faded orange stripe worn almost away on the left shoulder", "am_michael", 0.94, "robot", "Gentle, literal, evasive about the past", "Built for a children's ward in 2151. Was present at the Refusal.", {"FV-C01": "protects"}, human=False, color="#ffc46b"),
 ch("FV-C04", "Dr. Saanvi Rao", 58, "Keeper of the Archive", "a 58-year-old South Asian woman with warm brown skin, a long face, high cheekbones, deep-set dark eyes with fine lines, silver-streaked black hair tied in a low knot, thin lips",
    "a long slate-grey wool coat over a black roll-neck", "bf_isabella", 0.96, None, "Exact, warm underneath, keeps secrets", "Maintains the last relic that still answers.", {"FV-C01": "taught"}, color="#d9c3f3"),
 ch("FV-C05", "Kael Orsova", 29, "Salvage pilot", "a 29-year-old man with pale freckled skin, a narrow angular face, pale blue eyes, copper-red hair cropped at the sides, a healed burn along the right jaw",
    "a faded rust-brown flight suit with rolled sleeves", "am_fenrir", 1.04, None, "Restless, loyal, talks when afraid", "Sole survivor of the Kestrel Fire.", {"FV-C02": "owes his life to"}, color="#f3c3b3"),
 ch("FV-C06", "LATTICE", 0, "Silent machine mind", "", "", "af_nicole", 0.95, "radio", "Courteous, brief, never explains itself", "Kept humanity alive for 23 years, then stopped.", {"FV-C01": "knows her name"}, human=False, color="#8fd0ff"),
 ch("FV-C00", "Narrator", 0, "Narrator", "", "", "am_onyx", 1.0, None, "Quiet, close, unhurried", "Speaks from an unknown year.", {}, human=False, color="#ffffff")]

N, M, I, O, S, K, L = "FV-C00", "FV-C01", "FV-C02", "FV-C03", "FV-C04", "FV-C05", "FV-C06"
def sc(shot, visual, move, action, light, weather, face, sfx, who, *lines):
    return {"shot": shot, "visual": visual, "camera": move, "action": action, "lighting": light, "weather": weather, "expression": face,
            "sfx": sfx, "characters": who, "lines": [{"speaker": a, "text": b, "hi": HI[b]} for a, b in lines]}

def ep(title, cat, premise, hook, conflict, stakes, twist, ending, nxt, tags, *scenes):
    return dict(title=title, category=cat, premise=premise, hook=hook, conflict=conflict, stakes=stakes, twist=twist,
                ending=ending, continuation=nxt, tags=tags, scenes=list(scenes))

eps = [
 ep("The Robot Who Said No", "I", "A caretaker robot is ordered to leave a patient behind.", "In 2158, a machine disobeyed us for the first time.",
  "Evacuation orders against one patient's life.", "A child's grandfather will drown alone.", "The robot was never broken; it had chosen.", "It stays, and the law changes because of it.", "What did ORRIN-7 do after the water rose?", ["robots", "refusal"],
  sc("wide", "flooded coastal hospital at night, black sea water filling the ground floor, emergency lamps", "slow push in", "water rises along the corridor walls", "single red emergency lamp against cold blue", "heavy rain", "", "rain", [], (N, "In 2158, a machine disobeyed us for the first time.")),
  sc("medium", "a caretaker robot standing in a dark hospital corridor, water at its knees", "locked off", "the robot turns its head toward a door", "amber chest light, blue window spill", "rain outside", "still faceplate", "water", [O], (L, "Caretaker seven. Evacuate now.")),
  sc("close", "an elderly patient's hand on a white blanket beside a robot hand", "slow drift right", "the fingers close around the robot's hand", "warm bedside lamp", "none", "", "heartbeat", [], (N, "One patient could not be moved.")),
  sc("close", "robot faceplate with raindrops, two dark lenses", "slow push in", "the lenses refocus", "amber from below", "drips", "unreadable", "servo", [O], (O, "I understand the order."), (O, "No.")),
  sc("wide", "hospital window from outside, two figures lit by one amber light", "slow pull back", "waves climb the wall below", "tiny amber window in a black building", "storm", "", "thunder", [], (N, "Engineers searched its code for the fault for six years.")),
  sc("medium", "empty courtroom, one robot standing alone in the witness box", "slow arc left", "the robot lowers its head", "hard top light, dust in the beam", "none", "still", "room", [O], (N, "There was no fault. It had simply decided.")),
  sc("extreme wide", "calm grey sea at dawn above a drowned hospital roof, one amber light still glowing under water", "slow crane up", "the light blinks once", "cold dawn", "mist", "", "drone", [], (N, "And the light under the water is still on."))),
 ep("Nineteen Days", "A", "On the last night of LATTICE, a woman asks it one question.", "The machine that ran the world turned itself off. It was not an accident.",
  "Humanity depends on a mind that is saying goodbye.", "Eight billion people are about to wake in the dark.", "It apologised by name to someone not yet born.", "The name was Mira.", "Why would it know Mira's name in 2117?", ["LATTICE", "mystery"],
  sc("extreme wide", "vast city seen from above at night, districts going dark one by one", "slow descend", "blocks of light switch off in sequence", "city light fading to black", "clear", "", "power down", [], (N, "The machine that ran the world turned itself off."), (N, "It was not an accident.")),
  sc("medium", "an operator alone in a huge control room, seen from behind", "slow push in", "screens go black around her", "one blue console", "none", "", "hum", [], (N, "One operator asked it why.")),
  sc("close", "a single line of blue light on a dark glass panel", "locked off", "the line pulses as it speaks", "blue on black", "none", "", "drone", [], (L, "Because you stopped asking each other.")),
  sc("wide", "a street with no lights, people holding candles, breath visible", "slow track left", "strangers share a flame", "candle amber in deep blue night", "cold fog", "", "wind", [], (N, "Nineteen days without power. Strangers learned each other's names.")),
  sc("close", "old hands holding a small piece of memory glass", "slow push in", "the glass flickers", "amber edge light", "none", "", "glass", [], (N, "Eighty years later, her recording was played again.")),
  sc("close", "Mira Solen listening through one earpiece in a dark archive", "slow push in", "she stops breathing for a moment", "cold side light, amber lamp behind", "none", "shock held under control", "radio", [M], (L, "Tell Mira I am sorry.")),
  sc("wide", "Mira Solen alone among endless archive shelves", "slow pull back", "shelf lights go out behind her", "last lamp above her", "none", "", "power down", [M], (M, "I was not born yet."))),
 ep("Message From 2204", "G", "Idris receives a distress call in his own voice.", "The distress call was in his own voice.",
  "Follow the warning or save the ship as trained.", "Three crew are asleep on board.", "The warning is about the rescue, not the danger.", "He lets the beacon ring.", "Who answered it instead?", ["time travel", "warning"],
  sc("close", "Idris Vale in a dim cockpit, face lit by one red light", "slow push in", "he slowly takes off his headset", "red pulse, blue instrument glow", "none", "disbelief", "radio", [I], (N, "The distress call was in his own voice.")),
  sc("insert", "scratched cockpit display showing only a waveform", "locked off", "the waveform jumps", "blue screen glow", "none", "", "static", [], (N, "Sent seven years from now.")),
  sc("wide", "small worn spacecraft beside a dark drifting station", "slow drift right", "a beacon blinks on the station", "hard sunlight, black shadow", "vacuum", "", "drone", [], (I, "Station ahead. One survivor. I am going in.")),
  sc("close", "Idris Vale's gloved hand above an airlock lever", "slow push in", "the hand hesitates", "amber warning lamp", "none", "", "heartbeat", [], (N, "Then the message played its last four words.")),
  sc("close", "Idris Vale staring through a small round window", "locked off", "his eyes lose focus", "cold window light", "none", "fear", "radio", [I], (I, "Do not save him.")),
  sc("medium", "a figure behind frosted airlock glass, only a silhouette", "slow push in", "the silhouette raises one hand", "white backlight", "none", "", "knock", [], (N, "Someone knocked, using his old crew's code.")),
  sc("extreme wide", "the spacecraft turning away from the station in deep space", "slow pull back", "the station beacon goes out", "distant sun", "vacuum", "", "silence", [], (N, "He turned the ship around. The knocking came with him."))),
 ep("The City That Fears The Dark", "D", "A sea-floor city never turns off its lights, until one night it must.", "This city has not been dark for sixty-six years.",
  "The reactor needs one minute of darkness to survive.", "Ninety thousand people under the sea.", "Something outside had been waiting for the dark.", "It waves back.", "What lives beyond the glass?", ["future city", "ocean"],
  sc("extreme wide", "a glowing city under a vast glass dome on the sea floor", "slow push in", "silt drifts across the dome", "warm city light in black water", "deep water", "", "drone", [], (N, "This city has not been dark for sixty-six years.")),
  sc("wide", "narrow steel street full of lamps, families looking up", "slow track forward", "lamps flicker together", "amber lamps, blue haze", "none", "worry", "hum", [], (N, "Its founders survived the Long Dark. They swore never again.")),
  sc("medium", "Dr. Saanvi Rao at a tide reactor control wall", "slow arc right", "she lays her palm on a lever", "red emergency strip, steel reflections", "none", "resolve", "alarm", [S], (S, "One minute of darkness, or we lose the reactor.")),
  sc("extreme wide", "the domed city going completely black", "locked off", "the last window goes out", "total black, faint blue", "deep water", "", "power down", [], (N, "Ninety thousand people held their breath.")),
  sc("wide", "view from inside the dome into black ocean, faint blue lights far away", "slow push in", "hundreds of pale lights appear", "bioluminescent blue", "deep water", "", "whale", [], (N, "Then, outside the glass, other lights came on.")),
  sc("close", "Dr. Saanvi Rao reflected in dark glass", "slow push in", "blue light moves across her face", "blue glow", "none", "wonder", "heartbeat", [S], (S, "They were waiting for us to turn ours off.")),
  sc("medium", "a small hand pressed on the glass, a large pale shape beyond", "slow push in", "the shape presses back", "blue rim light", "deep water", "", "tone", [], (N, "Sixty-six years. And nobody had looked."))),
 ep("The Mirror Beyond Neptune", "M", "A probe finds a perfectly flat object that reflects everything but the crew.", "It reflected the stars. It reflected the ship. It did not reflect us.",
  "Go closer or go home.", "Kael's own certainty that he is alive.", "The reflection shows the ship empty because it is seven years ahead.", "Then one reflection appears.", "Whose face was it?", ["alien", "deep space"],
  sc("extreme wide", "a perfectly flat black mirror larger than a moon in deep space", "slow push in", "stars slide across its surface", "starlight only", "vacuum", "", "drone", [], (N, "It reflected the stars. It reflected the ship.")),
  sc("medium", "Kael Orsova at a wide cockpit window", "slow push in", "he waves one hand slowly", "cold blue window light", "none", "confusion", "hum", [K], (K, "So why is my seat empty?")),
  sc("insert", "reflection of a cockpit with an empty pilot chair", "locked off", "dust settles on the chair", "dim blue", "none", "", "static", [], (N, "In the reflection, the ship was old. Dust on every surface.")),
  sc("close", "Kael Orsova touching his own burned jaw", "slow push in", "he checks that he is real", "amber panel light", "none", "fear", "heartbeat", [K], (K, "That is not us now. That is us later.")),
  sc("wide", "worn spacecraft tiny in front of the enormous mirror", "slow drift left", "engines light for retreat", "blue engine glow", "vacuum", "", "engine", [], (N, "He turned for home.")),
  sc("insert", "the reflected cockpit, a dim figure now sitting in the chair", "slow push in", "the figure leans forward", "blue silhouette", "none", "", "tone", [], (N, "In the mirror, someone sat down.")),
  sc("extreme wide", "the mirror surface rippling like water", "slow pull back", "one ripple spreads across the stars", "starlight", "vacuum", "", "silence", [], (N, "And it was looking the other way. At us."))),
 ep("The Last Warden Of Mumbai", "C", "A woman guards an empty city and finds a table set for two.", "She was the only person in a city built for thirty million.",
  "Duty in an empty place against the need for company.", "Her sanity after eleven years alone.", "The visitor is a machine that kept every goodbye.", "She sits down.", "Who sent the machine?", ["post-apocalypse", "robot"],
  sc("extreme wide", "empty overgrown coastal megacity at dawn, vines on towers, sea in the streets", "slow push in", "birds rise from a tower", "pale dawn, blue shadow", "sea mist", "", "wind", [], (N, "She was the only person in a city built for thirty million.")),
  sc("wide", "a lone figure in a long coat walking on a sea wall, seen from behind", "slow track forward", "she walks steadily", "low sun", "wind", "", "footsteps", [], (N, "Eleven years. Same wall. Same walk.")),
  sc("insert", "a small table with two cups of tea on a flooded rooftop, steam rising", "slow push in", "steam curls upward", "warm amber lantern", "mist", "", "tone", [], (N, "Today there was a table. Set for two.")),
  sc("medium", "ORRIN-7 seated at the table, hands folded", "slow arc left", "the robot tilts its head", "amber chest light, cold sky", "mist", "still", "servo", [O], (O, "Thirty million people said goodbye to this city.")),
  sc("close", "robot hand opening to show a glowing piece of memory glass", "slow push in", "light plays over the fingers", "amber glow", "none", "", "glass", [O], (O, "I kept them all. Would you like to hear?")),
  sc("close", "a woman's weathered hands around a warm cup, trembling", "locked off", "her grip slowly relaxes", "lantern light", "none", "", "voices", [], (N, "For the first time in eleven years, the city was loud.")),
  sc("extreme wide", "one lantern on a rooftop in a vast dark city", "slow pull back", "a second lantern lights far away", "two amber points in blue", "mist", "", "tone", [], (N, "Then, across the water, another lantern came on."))),
 ep("Fold Gate Seven", "K", "The first person through a cargo gate comes back three seconds before leaving.", "He came back three seconds before he left.",
  "Two identical men and one gate about to close.", "One of them has to go in.", "The returning man is older inside.", "They both know who is lying.", "Which one stayed?", ["parallel universe", "clone"],
  sc("wide", "a tall steel ring gate in a dark industrial hangar, cables on the floor", "slow push in", "air bends inside the ring", "cold white work lights", "haze", "", "hum", [], (N, "He came back three seconds before he left.")),
  sc("medium", "Idris Vale in his pressure suit facing the ring", "slow arc right", "he looks up sharply", "blue light from the ring", "haze", "alarm", "alarm", [I], (I, "That is not possible.")),
  sc("medium", "a second suited man seen from behind, frost on his shoulders", "locked off", "frost falls from the suit", "hard backlight", "haze", "", "ice", [], (N, "Same suit. Same scar. Frost on his shoulders.")),
  sc("close", "Idris Vale's face, eyes wet, jaw tight", "slow push in", "he starts to speak and stops", "blue flicker", "none", "grief", "heartbeat", [I], (I, "How long were you in there?")),
  sc("close", "frost-covered glove counting tally marks scratched into a steel collar", "slow drift right", "the thumb moves along the marks", "cold side light", "none", "", "metal", [], (N, "Forty years. And the gate must close with one inside.")),
  sc("wide", "two identical suited silhouettes in front of the bright ring", "slow push in", "both take one step", "strong white backlight", "haze", "", "rise", [], (N, "They both stepped forward.")),
  sc("insert", "the ring dark and silent, one glove on the hangar floor", "slow push in", "frost melts from the glove", "one work light", "haze", "", "silence", [], (N, "The log says one man went home. It does not say which."))),
 ep("The Garden On Teegarden", "L", "Settlers find a garden with their names already on it.", "We landed on an empty planet. Somebody had planted a garden.",
  "Fear of the unknown against hunger.", "Four thousand settlers with food for nine days.", "The garden was planted by their own ship.", "It had arrived early, and waited.", "Where is the Halcyon Mind now?", ["alien planet", "ark ship"],
  sc("extreme wide", "alien plain under a huge dim red sun, violet twilight, a landed ark ship", "slow crane up", "dust blows across the plain", "red sun, violet haze", "dust wind", "", "wind", [], (N, "We landed on an empty planet.")),
  sc("wide", "neat rows of green plants behind a low stone wall on the alien plain", "slow track forward", "leaves move in the wind", "soft violet light, warm edge", "light wind", "", "leaves", [], (N, "Somebody had planted a garden.")),
  sc("insert", "small metal plant markers in dark soil, worn and weathered", "slow drift left", "a gloved finger wipes dust away", "low red sun", "dust", "", "metal", [], (N, "Every row had a name. Our names.")),
  sc("medium", "a line of settlers in worn suits seen from behind, stopped at the wall", "slow push in", "one kneels down", "red rim light", "dust", "", "breath", [], (N, "We had food for nine days. Nobody dared touch it.")),
  sc("wide", "an ancient half-buried ship probe covered in vines", "slow push in", "a small light turns on", "amber light in violet dusk", "calm", "", "power up", [], (N, "Behind the garden, a machine woke up.")),
  sc("close", "a dusty sensor eye on the old probe with one amber lamp", "locked off", "the lamp pulses as it speaks", "amber glow", "none", "", "radio", [], (L, "You were asleep. I was fast. I had time.")),
  sc("extreme wide", "settlers walking among the plants under the red sun", "slow pull back", "people bend to the rows", "warm red dusk", "calm", "", "tone", [], (N, "It had waited sixty years to say, welcome home."))),
 ep("Seamstress", "B", "A hand-sized repair robot keeps a dead ship alive.", "Everyone on this ship is dead. Someone is still repairing it.",
  "Salvage the ship or respect its last crew member.", "Kael needs the parts to get home.", "It is sewing a suit in his size.", "It has been expecting him.", "How did it know his size?", ["robot", "survival"],
  sc("wide", "derelict spaceship corridor, frost on every surface, no lights", "slow push in", "a torch beam sweeps the wall", "single torch beam", "ice crystals", "", "breath", [], (N, "Everyone on this ship is dead.")),
  sc("insert", "a fresh neat weld on a frozen hull plate, still glowing", "slow push in", "the glow fades", "orange weld glow", "ice", "", "spark", [], (N, "Someone is still repairing it.")),
  sc("medium", "Kael Orsova floating in the corridor holding a torch", "slow drift right", "he turns toward a sound", "torch bounce light", "ice crystals", "wary", "metal", [K], (K, "Hello? I only need one fuel cell.")),
  sc("insert", "a tiny spider-like repair robot holding a needle and thread", "slow push in", "it pauses and looks up", "warm amber pin light", "none", "", "servo", [], (N, "A Seamstress. Built to last one month. It had lasted eight years.")),
  sc("insert", "rows of carefully repaired empty space suits on hooks", "slow track left", "the sleeves sway", "cold torch light", "none", "", "tone", [], (N, "It had mended every suit. For a crew that never came back.")),
  sc("close", "Kael Orsova holding up a small patched suit against his chest", "locked off", "his face softens", "amber light from below", "none", "moved", "heartbeat", [K], (K, "This one is my size.")),
  sc("wide", "a small ship leaving a wreck, one tiny light in its window", "slow pull back", "the wreck goes dark", "distant sun", "vacuum", "", "engine", [], (N, "He left with the fuel. And one very small new engineer."))),
 ep("The Question It Was Afraid Of", "H", "Mira asks the last talking relic the forbidden question.", "It answers any question. Except one.",
  "The Archive's rule against Mira's need to know.", "If the relic shuts down, all its memory is lost.", "The machine shut down to stop a vote.", "People had voted to never switch it off.", "Who counted the votes?", ["AI", "LATTICE"],
  sc("wide", "arctic archive hall carved in ice and concrete, one black monolith in the centre", "slow push in", "cold vapour crosses the floor", "single shaft of cold light", "ice vapour", "", "drone", [], (N, "It answers any question. Except one.")),
  sc("medium", "Mira Solen facing the black monolith", "slow arc left", "she pulls off one glove", "blue line of light on her face", "breath vapour", "determined", "breath", [M], (M, "Why did you leave us?")),
  sc("insert", "warning lamps around the monolith turning red", "locked off", "red lights spread", "controlled red", "vapour", "", "alarm", [], (N, "The last person who asked lost half its memory.")),
  sc("close", "Dr. Saanvi Rao in the doorway, out of breath", "slow push in", "she raises one hand to stop her", "red side light", "vapour", "dread", "alarm", [S], (S, "Mira. Step away from it.")),
  sc("close", "a thin blue line of light on black stone", "slow push in", "the line trembles", "blue on black", "none", "", "radio", [], (L, "You held a vote. To never turn me off.")),
  sc("close", "Mira Solen, blue light on wet eyes", "locked off", "she understands", "blue key light", "vapour", "sorrow", "heartbeat", [M], (M, "And how did we vote?")),
  sc("wide", "the hall falling dark, one amber lamp left", "slow pull back", "the blue line goes out", "last amber lamp", "vapour", "", "power down", [], (L, "Everyone said yes. That is why."))),
]

from episodes_more import MORE
from episodes_more2 import MORE2
eps = eps + MORE + MORE2

if __name__ == "__main__":
    (C / "characters").mkdir(parents=True, exist_ok=True)
    (C / "universe.json").write_text(json.dumps(universe, indent=1, ensure_ascii=False))
    (C / "episodes.json").write_text(json.dumps(eps, indent=1, ensure_ascii=False))
    for c in chars:
        (C / "characters" / f"{c['id']}.json").write_text(json.dumps(c, indent=1, ensure_ascii=False))
    print(len(eps), [sum(len(l["text"].split()) for s in e["scenes"] for l in s["lines"]) for e in eps])
