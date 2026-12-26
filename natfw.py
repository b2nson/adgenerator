"""Native ad FRAMEWORK library (11-12 Benson): the Native tab no longer forces one skeleton. Each framework is reverse-engineered
from long-running winners in Grokbot's daily native swipefile (Meta Ad Library, active 24-211 days), and a concept gets paired with
the framework that fits it. The daily swipefile task adds new frameworks through POST /api/native/frameworks/ingest.

A framework = hook formula + its own beats + length + where the product enters + how it closes + its language profile."""
import os, json, re, time, secrets, threading

DATA = os.environ.get('ADGEN_DATA', '/data')
PATH = DATA + '/native_frameworks.json'
KEYF = DATA + '/native_fw.key'
_lock = threading.Lock()

# what the 19 winners actually do with language (measured on the raw copy, 11-12 swipefile)
LANGUAGE_FINDINGS = """LANGUAGE OF THE WINNERS (measured on 19 long-running natives, 11-12 swipefile; follow the framework's own profile on top of this):
- They read human because of SPECIFICS, not mistakes. Exact times ("2:47 AM", "9:47 on a Saturday night", "at 3:10 when the bus pulls
  up"), exact money ("$219 air purifier", "forty dollars I didn't really have"), named places and people ("Charlotte Amalie", "three
  roads over, the lane that dead-ends at the creek", "Bud's Package Store", "Dale"), named products she tried, and the house's own
  objects (the deep green velvet couch, the moose flannel sheets, the recliner). Aim for 1 concrete detail every 2-3 lines.
- Real dialogue with short tags. Other people talk in their own voice ("Each dog gets what it gets.", "You don't have a cleaning
  problem. You have a depth problem."). The best lines are said by someone else, not narrated.
- Rhythm: one-line paragraphs for punches ("That is a special kind of low.", "It was a stranger.", "Same BS.", "A beet."), then
  2-4 sentence paragraphs that breathe. 15-40% of paragraphs are 6 words or fewer.
- The narrator explains away her own mistakes kindly: "It turned out I'd actually been doing the right things. I'd just been bringing
  a surface tool to a problem that lived underneath the surface." The blame moves off her.
- Emojis: almost none. Only a pointing hand right before the link (👉) in 2 of 8 brands. Never in the story.
- Swearing: rare and only at the peak of anger. 1 of 8 brands swears ("PLEASE LISTEN TO ME RIGHT F*CKING NOW.", "Same BS.",
  "goddamn"), always censored. Metabolae censors the DRUG names (m*tformin, Oz*mpic) to slip past filters, not to sound human.
- Typos: none in the winners. Lowercase "i", missing apostrophes and misspellings do not appear. Rough edges come from run-ons,
  fragments, ALL CAPS on one word ("We HAD had a great time", "WRONG", "ONE question"), trailing "..." and asides in parentheses.
- Page name as a persona or a community: a person's name ("Joanne Hill", "Mary Johnson") or a club ("Cholesterol Relief
  Community", "The Joint Pain Journal", "Liver Support Community").
- Closings that feel like a person: "EDIT: so many of you asked for the link enough times, so here it is", "If the link still works
  when you click it...", a signature ("~ Sarah M.", "- Richard", "— Caroline M."), P.S. stacks of 2 to 7 lines where each P.S. kills
  one objection or re-opens the emotion ("P.S. He was 97."), and the "it is a small company, they run out" line said in passing."""

EARN_THE_CLICK = """EARN THE CLICK, DON'T SELL (Benson 11-12, from Zakaria): the post is a person's story, not a pitch. The reader should
feel she found something, not that she was sold something.
- The product shows up late (see the framework's reveal point), once, in the narrator's plain words, in 2 to 5 short paragraphs: what
  it is, why it reaches where the old stuff didn't, her doubt. No feature list, no specs, no bundle math, no "click below".
- Never "I finally found..." near the top. Never a summary opening. Every 5-10 lines leave something unfinished.
- The close follows the FRAMEWORK'S close style. Even the strongest close stays in her voice and points at what she lost by waiting.
- If a line could be on a product page, cut it."""

CELANI_TRUTH = """CELANI TRUTHS for the mechanism and the product (plain words): the smell is not on the surface; pee, drool and body oils
soak down into the fabric, the foam and the padding, dry there, and keep feeding bacteria, so it comes back when the room is warm or
humid. Sprays, baking soda and candles sit on top; scrubbing pushes it deeper; soaking it leaves a wet cushion. The Celani Odor Gun is
a little cordless gun that turns an enzyme formula into a mist fine enough to sink down where the smell lives without soaking anything
(press your hand on it after: barely damp). The enzymes break down the odor on a molecular level, so there is nothing left for the
smell to come back from, and the room smells like nothing. The little blue light only helps you see where to aim (never call it UV or
say it sanitizes). Safe to use around pets and kids. 30-day money-back guarantee. Never "pet-safe", never "100%"."""

# key, title, how
F = []


def fw(id, name, source, best_for, hook, beats, words, reveal, close, rough, notes=''):
    F.append(dict(id=id, name=name, source=source, best_for=best_for, hook=hook,
                  beats=[dict(key=k, title=t, how=h) for k, t, h in beats], words=words, reveal=reveal, close=close, rough=rough,
                  notes=notes, builtin=True))


fw('one_sentence_stranger', 'The stranger who said one sentence',
   'Petmizer "Joanne Hill" ghosting ad (active 166 days, direct competitor)',
   'Problem aware, nose-blind or social-shame concepts: something happened with a person and she never got told why.',
   'A social consequence nobody explained (the text that never came back, the friend who "suddenly remembered" somewhere to be) and '
   'her suspicion: "I think in those 10 minutes he smelled the one thing I had stopped being able to smell." No smell word in line 1.',
   [('hook', 'The thing nobody explained', 'The unexplained social loss, told as a scene with a time and a person. End on her suspicion.'),
    ('pride', 'What it cost her to have this home', 'The object or home she sacrificed for (the couch she saved 4 months for, the first place that felt like hers) and her pets, loved past reason.'),
    ('creep', 'It crept into everything', 'The smell creeping in over a year; her cover-up rituals before guests; watching faces for the flicker; the friend who left early; nobody ever said the word.'),
    ('ultimatum', 'The letter', 'An outside deadline that makes it serious: a lease line, a buyer walkthrough, the holiday at her house. She reads it 15 times.'),
    ('war', 'She went to war', 'Named fixes in the order she tried them, with money and nights ("forty dollars I did not really have"). Each worked 2 days, maybe 3.'),
    ('low', 'A special kind of low', 'The 1 a.m. scene on her knees sniffing her own couch, no longer trusting her own nose. One-line punch after it.'),
    ('stranger', 'It was a stranger', 'A pro who came for something else (a quote, a repair) presses his palm into the cushion and says ONE sentence that reframes it ("You do not have a cleaning problem. You have a depth problem.").'),
    ('reframe', 'Right idea, wrong place', 'He explains in plain words why her fixes failed (they never got down there; enzymes are fine, the delivery was wrong). Something unclenches: it was never her.'),
    ('found', 'What she landed on', 'She goes looking for something that reaches down. The product in 2-4 short paragraphs, no features list.'),
    ('quiet_results', 'Waiting for the relapse that never came', 'She braces for the 2-day letdown; it does not come, not even on the first humid week. The home smells like nothing.'),
    ('cost', 'What the year cost', 'What she lost to it (people, invitations, maybe a person). Then "If you are sniffing your own furniture at 1 a.m... nothing is wrong with you. I wish someone had told me. So now I am telling you." Link.')],
   (1300, 1800), 0.75, 'No P.S., no offer, no guarantee in the story: an emotional warning, then the link on its own line.', 'clean')

fw('unthinkable_confession', 'The unthinkable confession',
   'Petmizer "three cats" ad (active 166 days)',
   'Pet owners at the end of their rope: rehoming, giving up a room, avoiding family. Problem aware.',
   'Admit the shameful thought she would never say out loud ("late one night I caught myself doing quiet, shameful math about which '
   'one of them I could find a better home for"), then "So let me go first."',
   [('hook', 'The confession', 'The thought she is ashamed of, in a dark-room moment. Then the permission line: lots of people have had it and are too ashamed to admit it, so let me go first.'),
    ('proof_of_love', 'I am not careless', 'Proof she loves them: the rescues nobody wanted, the seniors, the routines. Specific names and habits.'),
    ('shrinking', 'My life got smaller', 'How the smell shrank her life room by room, who stopped coming, the door she keeps closed.'),
    ('fixes', 'What I threw at it', 'Named fixes, money, the cats going back to the same spot anyway.'),
    ('remark', 'The offhand remark', 'Someone with a pet job (vet tech, groomer) says something in passing that changes everything: they go back because THEY can still smell it down there, even when you cannot.'),
    ('delivery', 'A delivery problem', 'She works it out: everything she used treated the top of something that soaked all the way down.'),
    ('found', 'What could get down there', 'The product, short, in her words, her doubt.'),
    ('unexpected', 'The thing I did not expect', 'One surprising result (the cat stopped going there; she stopped closing the door), modest and specific.'),
    ('warning', 'Before you do something you would grieve', '"If you have caught yourself thinking that thought, please hear me before you do anything you would grieve." Link.')],
   (1200, 1700), 0.75, 'Warning in her voice, link, no P.S.', 'clean')

fw('ritual_that_stopped', 'The ritual that stopped',
   'Petmizer granddaughter-couch ad (166 days) + Pipitea pickle-jar ad (108 days) + Everly "stopped dancing" ad',
   'Unaware or problem aware of the cause; grandparents, long marriages, family visits. Strongest for nose-blind homeowners.',
   'A years-long little ritual with someone she loves, then the one time it did not happen ("For 6 years every Friday, Ellie launched '
   'herself onto my couch. Then one Friday she sat on the very front edge, knees together, hands in her lap.").',
   [('hook', 'The ritual and the break', 'The ritual in loving detail, then the day it broke, in one plain line. No explanation yet.'),
    ('dismissed', 'The signs she explained away', 'Small signals she talked herself out of: windows cracked "for a little air", coats kept on, the grandkid asking to go to the park.'),
    ('confirm', 'The moment she could not explain away', 'A second, sharper sign (a whispered comment, a holiday cut short) that makes it undeniable.'),
    ('typed', 'What she typed at 11:47 PM', 'She types the exact question into her phone ("why does my house smell like cat pee when I cannot smell it") and learns the word nose-blind. Short and stunned.'),
    ('detective', 'She becomes a detective', 'She tests her own house: the warm afternoons, the left end of the couch, sniffing the cushion with her face an inch away. The fixes she had trusted, named.'),
    ('why', 'Why it kept coming back', 'In her own words, from what she pieced together: it lives down in the cushion and comes back with the warmth.'),
    ('found', 'A little device', 'How she found the product, short, plain, her doubt.'),
    ('ritual_back', 'The ritual comes back', 'The payoff mirrors the hook exactly: the same Friday, the same flop onto the couch.'),
    ('warning', 'If your grandkids have drifted off the couch', 'A short warning to the reader who is where she was, then the link.')],
   (1300, 1800), 0.75, 'Warning, link, no P.S.', 'clean')

fw('insider_own_home', 'The insider whose own home failed',
   'Metabolae cardiologist ad (100 days) and coroner ad (54 days)',
   'Solution aware skeptics; concepts about why pro cleaning and sprays fail. The narrator is a pro (house cleaner 20 years, carpet cleaner, realtor, home stager, groomer).',
   'A credential with a hard number, then the twist that it happened to her: "I have cleaned 3,112 homes in 19 years. I can smell a cat '
   'house from the porch. Last month a client\'s kid walked into MY kitchen and said it."',
   [('hook', 'Credential, then the twist', 'Numbers that prove she knows this world, then the moment it turned on her own home. One-line paragraphs.'),
    ('insider', 'What I see in other people\'s homes', 'Insider truths from the job, with numbers and specifics (what the bucket water looks like after a "clean" couch, the Febreze before a showing).'),
    ('blind', 'How I missed it in mine', 'The blind spot: she smells clients\' houses, not her own. The pets, the room.'),
    ('trade_tricks', 'The tricks of my trade that do not work', 'She confesses the industry fixes she sold or used (shampoo, steam, ozone, the spray before the showing) and exactly why each one fails down in the padding.'),
    ('mentor', 'Who finally told me', 'An older peer she respects (a 30-year rescue lady, a retired restoration guy) explains it. Dialogue.'),
    ('mechanism', 'What is actually down there', 'The depth explanation with one analogy from the job.'),
    ('found', 'What I use now', 'The product, named plainly as what she now uses in her own home and recommends to clients. Her early doubt.'),
    ('proof', 'What happened in my house', 'The kid comes back, the client notices, specific and modest.'),
    ('confession_close', 'I do not get paid to say this', '"I do not work for them." Who she is writing this for. Link. A P.S. about one trade trick to stop doing tonight.')],
   (1500, 2200), 0.65, 'Signature line ("- Linda, 19 years cleaning houses"), link, 1-2 P.S. lines.', 'clean')

fw('one_question', 'The one question',
   'Metabolae Caribbean-cruise ad (93 days) + BioRoot Italian-ER ad (69 days)',
   'Solution aware: she has tried the usual answers. An outsider in an unfamiliar place asks one question that exposes what everyone back home does wrong.',
   '"A woman who has fostered 40 dogs asked me ONE question in her kitchen that made 3 years of my cleaning look backwards."',
   [('hook', 'The one question', 'The outsider, the place, the promise that one question changed it. ALL CAPS on ONE.'),
    ('setting', 'Where I was', 'The trip or visit in real detail (why she was there, what she saved for, who she was with).'),
    ('incident', 'What happened there', 'The embarrassing or scary moment that put her in front of this person.'),
    ('question', 'The question', 'The exact question, word for word, and her wrong answer.'),
    ('contrast', 'What we do back home', 'The outsider explains why the usual way (spray, scrub, cover, replace) treats the surface. Dialogue, one analogy.'),
    ('criteria', 'What it has to do', 'The outsider\'s 3 rules for anything that really works: it has to reach down, break it down, and not soak the couch.'),
    ('search', 'Trying to find it', 'Back home she hunts; most things fail rule 1. Named.'),
    ('found', 'The one that met all 3', 'A trusted person points her to the product; it meets the rules. Short.'),
    ('results', 'What changed, honestly', 'Gradual, specific moments in her own house.'),
    ('close', 'Check before you wait', 'Guarantee and "it was in stock when I ordered" in her voice, link, 2-3 P.S. lines each killing an objection.')],
   (1500, 2200), 0.6, 'Guarantee in her voice, link, P.S. stack of 2-3.', 'clean')

fw('all_caps_warning', 'The ALL CAPS warning',
   'Rosabella COPD ad ("PLEASE LISTEN TO ME RIGHT F*CKING NOW")',
   'Angry, burned-out buyers who have been told "it is fine". Problem or solution aware. Use when the concept has a clear villain (the carpet guy who says it is clean, the husband who says he cannot smell anything).',
   'A conditional callout, then a caps plea: "If you have 2 dogs and your carpet guy says it is clean but you STILL smell it when you '
   'walk in. PLEASE LISTEN TO ME RIGHT F*CKING NOW." Then the worst moment in one line.',
   [('hook', 'The plea', 'Conditional callout + the caps plea + the worst moment (the grandson who said it, the buyer who walked out) in 2 lines.'),
    ('history', 'Years of the same BS', 'Every visit, the same answer from the person who should know ("Looks clean." "I do not smell anything."). Dialogue, "Same BS." as its own line.'),
    ('worst', 'The day it blew up', 'The full scene of the worst moment.'),
    ('new_person', 'Someone finally showed me', 'A new person proves it: turns off the lights and the blue light shows every spot she "cleaned". She is furious and relieved.'),
    ('why', 'Why nothing I did worked', 'The depth explanation, plain, with one analogy.'),
    ('criteria', 'What to look for', 'The new person\'s short list of what actually works, and the cheap stuff that does not.'),
    ('found', 'Only one did it', 'Her search, the product that met the list. Short.'),
    ('after', 'After', 'What changed in her house and with the people in her story.'),
    ('ps', 'P.S. stack', 'Link, then 4-6 P.S. lines, each knocking out ONE objection or re-opening the emotion (price, "my house does not smell", "I tried enzyme cleaners", "I am too tired"). The last one returns to the hook person.')],
   (1600, 2400), 0.7, 'Link plus a long P.S. stack (4-6).', 'heavy')

fw('did_everything_right', 'I did everything right',
   'BioRoot ulcerative-colitis ad ("On May 3, I saw blood on the toilet paper again", 103 days)',
   'Diligent cleaners and cat owners who scoop, wash and still smell it. Solution aware. The "it was never the litter" family of concepts.',
   'A dated moment and the sign that came back: "On May 3, Moose peed on the left end of the couch again. I checked twice." Then a '
   'column of one-line things she did right, then "And there it was."',
   [('hook', 'Dated moment, it came back', 'Date, the sign, "I checked twice. As if looking again would make it go away."'),
    ('checklist', 'Everything I did right', '6-10 one-line sentences of exactly what she did (scooped twice a day, washed the covers, bought the $28 crystals, the steel boxes). Then "And there it was."'),
    ('question', 'The question', '"If I was doing everything right, why was it still there?" That question followed her for months.'),
    ('cost', 'What it was costing', 'Money, time, people, her back, the invitations she stopped sending.'),
    ('specialist', 'The person with the analogy', 'Someone who knows (a restoration tech, a rescue lady) gives one analogy that makes it click ("you have been mopping the floor while the sink overflows downstairs").'),
    ('quality', 'Not all of them are the same', 'Why the stuff she bought did not get there; what to look for instead.'),
    ('found', 'That search led me to', 'The product that met it. Short, plain.'),
    ('healing', 'Slowly, then', 'Honest, gradual results in moments.'),
    ('edit', 'EDIT and P.S.', '"EDIT: enough of you asked for the link, so here it is", a signature like "~ Diane M.", then 1-2 P.S. lines (the guarantee as something she checked; the hook person).')],
   (1200, 1800), 0.7, 'EDIT line + signature + 1-2 P.S.', 'light')

fw('short_relapse', 'The short relapse',
   'BioRoot "The Joint Pain Journal" ad (514 words, 67 days)',
   'A SHORT native (400-650 words) for any concept with a "it was better and then it came back" moment. Good for testing hooks fast.',
   '"I went to bed thinking how nice it was that the house finally smelled normal. At 6:40 a.m., the hallway changed the subject."',
   [('hook', 'Relief, then the relapse', 'The good stretch, then the exact time it came back. Short lines.'),
    ('cycle', 'The almost-normal cycle', 'How she had learned to live in 2-day windows; what she plans around now.'),
    ('blame', 'What I told myself', 'The self-blame and the slow giving up, in 3-5 short lines.'),
    ('new_rule', 'My new rule', 'She stopped believing promises and started asking one question about anything she buys: does it actually get down there?'),
    ('found', 'The one that passed', 'The product in 2-3 short paragraphs.'),
    ('realistic', 'Not perfect, better', 'Realistic hope: fewer mornings bracing at the door.'),
    ('close', 'Maybe the first goal', '"Maybe the first goal is not a house that smells like a candle. Maybe it is not bracing every time someone knocks." Link.')],
   (420, 650), 0.6, 'One reflective line, link. No P.S.', 'clean')

fw('house_that_should_smell', 'The house that should smell, but does not',
   'Pipitea misdelivered-package ad (125 days) + Clover rescue-mentor ad + Benson\'s own Diane/Bev draft',
   'Any avatar; the strongest proof-by-contrast framework. A chance errand puts her inside a home with MORE pets than hers that smells like nothing.',
   '"The mailman left my neighbor\'s package on my porch. I walked it 3 houses down, and when Bev opened the door I held my breath. She '
   'has 15 cats. Her house smelled like coffee."',
   [('hook', 'The errand and the door', 'The mundane accident (wrong package, borrowed casserole dish, towels for the rescue) and the shock at the door.'),
    ('her_house', 'Meanwhile, my house', 'Back to her own life: her pets, the routine, the people who stopped coming, the moment that made her ashamed.'),
    ('fixes', 'Everything I had tried', 'Named, ordered, with money. "I added it up on the back of an envelope once."'),
    ('blurt', 'What I blurted out', 'At the door she blurts the question ("What litter do you use?"). The host laughs: "The cheapest clay at the feed store."'),
    ('porch', 'On the porch step', 'The host explains why it was never the litter: where pee goes after the box, how it dries and keeps feeding, why her sprays never got there. Dialogue.'),
    ('demo', 'Watch', 'The host shows her, right there: mist over the sofa arm, no puddle; press your hand on it, barely damp.'),
    ('found', 'What it is called', 'The product named here by the host, short, plus her "great, another spray" doubt.'),
    ('home', 'At home', 'She does her couch standing up; the moment she comes home from the store and does not get hit at the door.'),
    ('noticed', 'Someone else noticed', 'The person who hurt her in the beginning says it out loud.'),
    ('edit', 'EDIT', '"EDIT: so many of you asked what she uses. Here it is." with the link, a signature, and at most 1 P.S. that kills the money objection.')],
   (1400, 1900), 0.65, 'EDIT line with link, signature, then at most 1 P.S. (the money objection).', 'light')

fw('came_back_different', 'It came back different',
   'Clover "I left my dog with my neighbor for a month" ad (211 days, longest-running in the file)',
   'Pet owners; works when the concept is "someone else does something you do not know about". Curiosity-heavy, problem aware.',
   '"I came home from my sister\'s in Florida after 2 weeks and for the first time in 3 years my house did not hit me at the door. My '
   'house-sitter did something. It took me 2 weeks to find out what."',
   [('hook', 'Came back, did not recognize it', 'The return, the surprise, the promise of a secret, "and it made me realize nobody ever told me".'),
    ('before', 'How it had been', 'Her pets, the smell, the years of trying, the vet/cleaner who said that is just how it is.'),
    ('investigate', 'Trying to figure out what she did', 'She checks the trash, the cabinets, asks; nothing obvious. Fun, short lines.'),
    ('relapse', 'Then it came back', 'She goes back to her usual routine and in a week it is back.'),
    ('reveal', 'The house-sitter explains', 'The sitter (a retired groomer or shelter worker) explains the standard practice from her job and why the usual way fails down in the cushions.'),
    ('found', 'What she used', 'The sitter pulls the product from her bag. Short.'),
    ('proof', 'Every day since', 'Modest, specific.'),
    ('ps', 'P.S. why nobody tells you', 'Link, then 2 P.S. lines: what the sitter did for 20 years at work, and "ask yourself why nobody mentioned it".')],
   (1300, 1900), 0.72, 'Link + 2 P.S. lines.', 'clean')

fw('third_party_hero', 'The neighbor who stepped in',
   'Pipitea "I got 47 riders out of bed" ad (73 days): title-case headline as the first line, narrator is not the sufferer',
   'Proxy buyers (gift for mom, the son who visits, the neighbor). Works for "old person smell" and widow avatars.',
   'A title-case headline line: "I Drove 6 Hours To Tell My Mom Her House Smelled. I Could Not Say It." Then "I am not ..." lines.',
   [('hook', 'Headline line, who I am to her', 'Title-case headline sentence, then short lines on who the narrator is (and is not) to the person.'),
    ('scene', 'The scene', 'The moment he/she saw it: the person alone, the smell, what was at stake (the grandkids not visiting, the church friends on the porch).'),
    ('step_in', 'What I did that day', 'The practical, imperfect help (opened every window, scrubbed, bought her candles).'),
    ('relapse', 'It did not hold', 'Back the next weekend, same smell, her embarrassment.'),
    ('learned', 'What I learned', 'A friend in the trade explains why: it is down in the chair and the bedding. Dialogue.'),
    ('found', 'What I brought her', 'The product, why he trusted it with her (no bucket, no kneeling, cordless).'),
    ('her_day', 'Her Sunday now', 'Her own routine with it; the visit that finally happened.'),
    ('reflection', 'What I tell other sons', 'Short reflection; link; 2-3 P.S. lines (it is easy for her to use, the guarantee, the buy-more-get-one if it is on).')],
   (1200, 1900), 0.65, 'Link + 2-3 P.S.', 'clean')

fw('event_countdown', 'The event countdown',
   'Everly "the morning of my daughter\'s engagement party" ad (53 days): event deadline + identity resume, ending "Your move."',
   'Hosts and proud homemakers; holiday and event concepts (Thanksgiving, bridal shower, the house showing).',
   '"The morning of my daughter\'s bridal shower at MY house, I stood in the living room with 3 candles lit, trying to figure out how '
   'to make it not smell like 4 cats."',
   [('hook', 'The morning of', 'The event, the clock, what she is doing to cover it.'),
    ('identity', 'Who I used to be', 'A resume of the woman she was ("PTA president, the woman who hosted Thanksgiving for 22 and never sat down") and how it slipped.'),
    ('creep', 'Not all at once', 'How it crept in; the small humiliations, named.'),
    ('fixes', 'Everything I tried', 'Named, ordered, money.'),
    ('chair', 'The person in the chair', 'A casual expert at a routine appointment (her groomer, the carpet guy measuring for new carpet) says it is not her fault and explains, then pulls the product from under the counter.'),
    ('try', 'The week before', 'She uses it before the event, doubts it.'),
    ('event', 'The day itself', 'The event happens; a guest says it out loud.'),
    ('close', 'Your move', 'Who else has started using it (people in her story, by name), link, end with "Your move."')],
   (1400, 2000), 0.6, '"Your move." + link.', 'clean')

fw('love_story', 'The love story that went quiet',
   'Everly "My husband stopped dancing with me the year he turned 63" ad (53 days)',
   'Long marriages, widows, couples 55+. Unaware or problem aware. The smell is the hidden reason a shared habit stopped.',
   '"My husband stopped sitting in his recliner the year we got Moose. I did not notice at first, and that is the part I still cannot '
   'forgive myself for."',
   [('hook', 'What stopped', 'The shared habit that quietly stopped, and her guilt for not noticing.'),
    ('how_we_met', 'How we met', 'A specific, warm memory from decades ago (the wedding, the Tom Collins, the dance).'),
    ('decline', 'The quiet years', 'How the home changed; he moved to the kitchen chair; company stopped; she blamed age.'),
    ('her_shame', 'What I did not tell anyone', 'Her own private shame about the house, in detail.'),
    ('friend', 'Dinner at Linda\'s', 'At a friend\'s house with 2 dogs and no smell she asks; the friend explains why it is down in the chair, not in the air.'),
    ('demo', 'She showed me', 'The friend shows her on her own couch: the mist, press your hand, barely damp. Names it.'),
    ('home', 'Our recliner', 'She does it at home; he sits back down without a word.'),
    ('dream', 'He is humming again', 'The habit comes back in a short scene that mirrors the hook.'),
    ('close', 'That is what it did for this house', 'Warm loss-aversion close ("every night you wait...") and 👉 link.')],
   (1500, 2200), 0.7, 'Loss-aversion paragraph + 👉 link.', 'clean')

fw('zakaria_classic', 'Zakaria classic (the old default)',
   'The structure the Native tab used until 11-12 (Uvola winner + Zakaria autopsies)',
   'Fallback when nothing else fits; long, full-arc story.',
   'A charged moment with a time, place or person; open loop; no product, brand or category.',
   [], (1500, 2200), 0.6, 'EDIT + P.S. stack.', 'light')

BUILTIN = {x['id']: x for x in F}

ROUGH = {
    'clean': 'ROUGH EDGES: none. Clean, natural typing like the winners: no typos, no swearing. Human feel comes from specifics, '
             'fragments, one ALL CAPS word now and then, asides in parentheses.',
    'light': 'ROUGH EDGES (light): at most 1 censored swear at the emotional peak (d*mn, sh*t) and at most 1 small natural slip (a run-on, '
             'a missing comma). No misspellings of Celani, numbers, the offer or the guarantee.',
    'heavy': 'ROUGH EDGES (heavy, this framework is angry): 2 to 3 censored swears at the peaks (F*CKING, BS, sh*t, goddamn), ALL CAPS '
             'lines for the plea, run-ons. Still no misspelled names, numbers, offer or guarantee. Never swear in the P.S. about the guarantee.',
}


def _load():
    try:
        return json.load(open(PATH))
    except (OSError, ValueError):
        return {'frameworks': [], 'log': []}


def all_frameworks():
    extra = [x for x in _load().get('frameworks', []) if x.get('id') not in BUILTIN]
    return list(BUILTIN.values()) + extra


def get(fid):
    return next((x for x in all_frameworks() if x['id'] == fid), None)


def summary(fw):
    return f"{fw['id']}: {fw['name']}. Best for: {fw['best_for']} Hook: {fw['hook'][:220]}"


def pick(concept_text, used=(), model='auto'):
    """choose the framework that fits the concept best; prefer ones not used yet for this concept"""
    import llm
    fws = [x for x in all_frameworks() if x['id'] != 'zakaria_classic']
    menu = '\n'.join('- ' + summary(x) for x in fws)
    p = f"""Pair this Celani native ad concept with the native-ad framework that will make the strongest, most believable story for it.
CONCEPT:
{concept_text[:3500]}
FRAMEWORKS (reverse-engineered from long-running winners):
{menu}
ALREADY USED FOR THIS CONCEPT (pick something else unless nothing else fits): {', '.join(used) or 'none'}
Pick the best one and 2 runners-up. Reply JSON only: {{"id": "framework id", "why": "one sentence on why it fits this concept",
"runners_up": ["id", "id"]}}"""
    try:
        r = llm.copy(p, 0.3, model)
        if get(r.get('id')):
            if r['id'] in used:   # 11-12: never repeat a framework for the same concept while unused ones remain
                alt = [x for x in (r.get('runners_up') or []) if get(x) and x not in used]
                if alt:
                    r['why'] = f"Runner-up for this concept ({r['id']} was already used). " + str(r.get('why') or '')
                    r['id'] = alt[0]
                elif any(x['id'] not in used for x in fws):
                    return pick(concept_text + '\nDo NOT pick: ' + ', '.join(set(used)), used, model) if '\nDo NOT pick' not in concept_text else r
            return r
    except Exception:
        pass
    left = [x['id'] for x in fws if x['id'] not in used] or [x['id'] for x in fws]
    return dict(id=left[0], why='first framework not used yet for this concept', runners_up=[])


def beats_of(fwk, fallback):
    return [(b['key'], b['title'], b['how']) for b in fwk['beats']] if fwk and fwk.get('beats') else fallback


def prompt_block(fwk):
    if not fwk or fwk['id'] == 'zakaria_classic':
        return ''
    lo, hi = fwk['words']
    return f"""FRAMEWORK FOR THIS AD: "{fwk['name']}" (reverse-engineered from {fwk['source']}).
HOOK FORMULA: {fwk['hook']}
WHERE THE PRODUCT ENTERS: not before {int(fwk['reveal'] * 100)}% of the post.
CLOSE: {fwk['close']}
{ROUGH.get(fwk.get('rough'), ROUGH['light'])}
{('NOTES: ' + fwk['notes']) if fwk.get('notes') else ''}
Follow THIS framework's beats below, not any other skeleton. Use the example hook only as a pattern: write a new one for this concept.
LENGTH: about {fwk['words'][0]}-{fwk['words'][1]} words. Every paragraph must move the story; cut any setup that does not.
{NARRATOR_VARIETY}
{CRAFT_LIMITS}
{KEVIN}
{source_block(fwk)}
WHO REVEALS THE CAUSE: the person this framework names (the stranger who came for a quote, the vet tech, the outsider on the trip,
the house-sitter, the friend at dinner, her own late-night search...). Do NOT default to a woman who runs a cat rescue unless this
framework is "The house that should smell, but does not". The research quotes are for her words and her failed fixes, not the plot.
AFTER SHE BUYS IT: at most about 150 words from ordering to the moment it works (use it once, one test like a muggy week, one sensory
moment at the door). Then go straight to the payoff scene with the person from the hook. Do not narrate every room she sprayed.
P.S. LINES: at most 2 in total, unless this framework's CLOSE asks for a longer stack. Never put free gifts or "in stock" in a P.S.
PRODUCT SECTION, HARD LIMIT: the product gets at most 120 words in total across the whole post (not counting the close). Say only what
it is in her words, why it reaches where the old stuff did not, and her doubt. Of these extras use AT MOST ONE in the whole story, and
only if it is part of a scene: the blue light, the room smelling like nothing, the guarantee. Never mention free gifts, bundles, discounts or price
unless the framework's CLOSE asks for an offer line. No sentence a product page could use.
FRESH CAST: invent new names, family, towns and pets for this ad. Do not reuse names from Benson's earlier drafts or the examples
(Diane, Carol, Sharon, Megan, Lily, Eli, Nora, Bev, Barb, Walt, Ruthanne, Moose, Pepper, Biscuit, Walter, Otis, Gary, Ray, Ron, the Hampton Inn). Different ads must not feel like the same woman."""


def key():
    if not os.path.exists(KEYF):
        with open(KEYF, 'w') as f:
            f.write(secrets.token_urlsafe(24))
        os.chmod(KEYF, 0o600)
    return open(KEYF).read().strip()


def ingest(items, source=''):
    """add or update frameworks found by the daily swipefile task; builtin ids are never overwritten"""
    out = []
    with _lock:
        d = _load()
        have = {x['id']: x for x in d.get('frameworks', [])}
        for it in items[:20]:
            fid = re.sub(r'[^a-z0-9_]+', '_', str(it.get('id') or it.get('name') or '').lower()).strip('_')[:40]
            beats = [dict(key=re.sub(r'[^a-z0-9_]+', '_', str(b.get('key') or b.get('title') or 'beat').lower())[:30],
                          title=str(b.get('title') or '')[:80], how=str(b.get('how') or '')[:600]) for b in (it.get('beats') or [])[:16]]
            if not fid or fid in BUILTIN or len(beats) < 4:
                continue
            w = it.get('words') or [1200, 1800]
            have[fid] = dict(id=fid, name=str(it.get('name') or fid)[:80], source=str(it.get('source') or source)[:300],
                             best_for=str(it.get('best_for') or '')[:400], hook=str(it.get('hook') or '')[:600], beats=beats,
                             words=[int(w[0]), int(w[1])], reveal=float(it.get('reveal') or 0.65), close=str(it.get('close') or '')[:300],
                             rough=it.get('rough') if it.get('rough') in ROUGH else 'clean', notes=str(it.get('notes') or '')[:800],
                             builtin=False, added=time.strftime('%Y-%m-%d'))
            out.append(fid)
        d['frameworks'] = list(have.values())
        d.setdefault('log', []).append(dict(t=time.time(), source=source[:200], added=out))
        d['log'] = d['log'][-60:]
        tmp = PATH + '.tmp'
        json.dump(d, open(tmp, 'w'))
        os.replace(tmp, PATH)
    return out


# ---- 11-12 Benson "every ad is the same woman": the real source ad as a rhythm model, varied narrators, banned stock lines, copy check
_SRC = None


def _sources():
    global _SRC
    if _SRC is None:
        try:
            _SRC = json.load(open(os.path.join(os.path.dirname(__file__), 'native_sources.json')))
        except Exception:
            _SRC = {'excerpts': {}, 'corpus': []}
    return _SRC


STOCK = [  # phrases the writer kept reusing across ads (11-12 audit of 7 drafts) + lines lifted from the swipefile
    r'as if looking (again|a second time)', r'checked (it )?twice', r'that search led me to', r'came on a (monday|tuesday|wednesday|thursday|friday|saturday)',
    r'shut the cats in the (bed)?room', r'(cried|cry) (over|into) (a|the) (casserole|couch|sink)', r'casserole dish', r'barely damp',
    r'read (that part|the guarantee|it|the 30-day money-back guarantee) twice', r'thanksgiving (turkey|ham)', r'(gone|passed) (\d+|four|five) years ago',
    r'cried like a (d\*mn )?fool', r'hotel by the highway', r'motel (out )?by the highway', r'i never had to\.', r'my back thanked me',
    r'nose blind for \d+ years', r'like a crazy woman', r'that question followed me', r'every week i waited', r'i quit counting at',
    r'here\'s the part i didn\'t see coming', r'the part i didn\'t (see coming|expect)']
_RX = re.compile('|'.join(STOCK), re.I)


def _grams(t, n=6):
    w = re.findall(r"[a-z0-9']+", t.lower())
    return {' '.join(w[i:i + n]) for i in range(len(w) - n + 1)}


_CG = None


def copied(text, n=6):
    """runs of 6+ words lifted from the swipefile ads"""
    global _CG
    if _CG is None:
        _CG = set()
        for c in _sources()['corpus']:
            _CG |= _grams(c, n)
    common = {'i don t know what to', 'for the first time in', 'at the end of the', 'i didn t want to', 'i sat at the kitchen table', 'sat at the kitchen table with', 'the girl at the pet store'}
    return sorted(g for g in _grams(text, n) & _CG if g not in common)


def problems(beats):
    """[(beat key, [issues])] for stock phrases, swipefile copies, and cost tallies"""
    out = []
    for b in beats:
        t = b.get('text') or ''
        iss = [f'stock phrase "{m.group(0)}"' for m in _RX.finditer(t)]
        iss += [f'copied from a swipefile ad: "{g}"' for g in copied(t)]
        if len(re.findall(r'\$\s?\d', t)) >= 3:
            iss.append('3+ dollar amounts in one beat: it reads like a receipt; keep one telling number')
        if iss:
            out.append((b['key'], iss))
    return out


def source_block(fwk):
    ex = _sources()['excerpts'].get(fwk['id'] if fwk else '')
    if not ex:
        return ''
    return f"""RHYTHM MODEL: the real winning ad this framework comes from (page "{ex['page']}", {ex['words']} words; first part below).
Study HOW it moves: sentence length, when it cuts to a one-line paragraph, how long a scene runs before the next turn, how other people
talk, how little it explains. Then write your own story in that rhythm. NEVER copy its words: no run of 5 or more of its words, none
of its images, names, places or jokes. It sells a different product; ignore its claims.
<<<
{ex['excerpt']}
>>>"""


NARRATOR_VARIETY = """NARRATOR: make her (or him) a specific, fresh person for THIS concept, not a default. Vary from ad to ad:
age anywhere 38-74; married (the husband is in the story and has opinions), divorced, single, remarried, or widowed only if the
framework is about loss; a real job or former job (dental hygienist, school bus driver, nurse, bookkeeper, realtor, hairdresser,
postal carrier, church secretary...); where she lives (an apartment, a townhouse, a farmhouse, a condo in Florida); 1 to 5 pets with
ordinary names. Do not make her a 63-year-old widow whose husband died 4 years ago; that woman has been written too many times."""

CRAFT_LIMITS = """CRAFT LIMITS: at most 1 coincidence in the plot. Explain the mechanism ONCE, through one person's line, never twice. No
numbered lists or rule lists. Money: one telling number in the whole post, not a tally or a receipt. The best line in the ad must be
said by someone other than the narrator. Banned stock lines (they make every ad read like the same writer): "as if looking again would
make it go away", "checked twice", "that search led me to", "it came on a Thursday", "shut the cats in the bedroom", crying over a
casserole dish or sink, "barely damp" (find another way to show it is not wet), "read the guarantee twice", "the size of a Thanksgiving
turkey", "passed 4 years ago", "the hotel/motel by the highway", "I never had to", "that question followed me", "every week I waited",
"the part I didn't see coming"."""


def repair(r, model='auto'):
    """rewrite only the sentences the check flags; keep everything else word for word"""
    import llm
    probs = problems(r.get('beats') or [])
    if not probs:
        return r, []
    bad = {k for k, _ in probs}
    todo = [dict(key=b['key'], text=b['text'], fix=dict(probs)[b['key']]) for b in r['beats'] if b['key'] in bad]
    p = f"""These beats of a first-person native ad have flagged lines. For each beat, rewrite ONLY the flagged sentences so they say the
same thing in fresh, specific, plain words (a new concrete detail beats a stock phrase). Keep every other sentence exactly as written,
keep the paragraph breaks, no em dashes, numbers as digits. Never remove or reword approved claims ("safe to use around pets and kids",
the 30-day money-back guarantee, the enzymes breaking the odor down on a molecular level).
{json.dumps(todo, ensure_ascii=False)}
Reply JSON only: {{"beats": [{{"key": "...", "text": "the whole beat with only the flagged sentences changed"}}]}}"""
    try:
        out = llm.copy(p, 0.6, model)
        new = {x['key']: x['text'] for x in out.get('beats', []) if x.get('text')}
        for b in r['beats']:
            if b['key'] in new and len(new[b['key']]) > len(b['text']) * 0.6:
                b['text'] = new[b['key']]
    except Exception:
        pass
    return r, probs


# ---- 11-12 Kevin Viet Tran "How I rewrite Native Ads from Scratch": his edit pass, as rules + a second pass after writing
KEVIN = """KEVIN'S EDIT RULES (a working native-ad editor, from watching him rewrite a winning ad line by line). His test for every
sentence: "Does a real person actually talk like this?" He mostly CUTS:
1. AI STOPS: a short dramatic fragment tacked on for effect after the point is made. Cut them. His examples: "I dropped a glass into the
   sink. Just dropped it." / "That's what Saturdays are. Or were." / "I've been blaming getting older. That was the big one." / "I made a
   decision that morning. Not a dramatic one. Just a quiet one." / "That was the goal. That was the line in the sand." / "That last part
   mattered most." / "I went to see my doctor that Tuesday. Immediately."
2. STACKED TRIPLETS: three or more parallel sentences hammering one point ("As if... As if... As if...", "The one who shook. The one who
   had to lay down. The one who said...", "To put words to it. To understand... To understand..."). Keep the first, cut the rest.
3. DECORATIVE OVER-DETAIL: specifics piled on for texture that no one would say out loud ("at 7:14 in the morning, in my robe, holding a
   piece of dried fruit that had rolled under the cabinet two days earlier and missed the broom", "long enough for the sun to move
   across the kitchen"). Keep a detail only if the story uses it later or it hurts. One sharp detail beats four.
4. EXPLAINING THE FEELING after showing it ("That sentence wrecked me. Because it wasn't about pancakes, it was about her understanding
   that her grandma was breaking down. That the woman she'd been believing in..."). Say it once, short, then move.
5. SAYING IT TWICE: the mechanism, the list of failed things, the realization. If a later line repeats an earlier one, cut the later one.
6. OVER-DESCRIBED GESTURES: "She nodded the way she nods when she doesn't really believe you but she's too polite to push" becomes "She
   looked sad." Plain beats clever.
7. JARGON: a word the reader may not know becomes the plain word ("punicalagins" becomes "the ingredient").
8. He keeps: the open-loop hook, the scene with the other person, the root-cause line, her doubt, the guarantee as her way out, the payoff."""


def kevin_pass(r, model='auto'):
    """second pass: edit the draft like Kevin. Only cuts and plain-word swaps; never new plot, never new claims"""
    import llm
    beats = [dict(key=b['key'], text=b['text']) for b in r.get('beats') or []]
    if not beats:
        return r, 0
    before = sum(len(b['text'].split()) for b in beats)
    p = f"""You are editing a first-person native ad the way this editor does. Apply his rules to every beat.
{KEVIN}
Only cut, merge, or swap a word for a plainer one. Do NOT add new events, details, claims or lines.
APPROVED CLAIMS: never cut or reword these, they are approved and true: "safe to use around pets and kids", the 30-day money-back
guarantee, the enzymes breaking down the odor on a molecular level, the mist that sinks in without
soaking, the blue light as a spot finder, "for good". Do not judge claims at all; that is not your job in this pass. Keep the hook's first 3 lines, every
line of dialogue that carries the story, the root-cause line, the product lines, the link and the EDIT/P.S. close exactly as they are
unless a rule above cuts part of them. Keep paragraph breaks (\\n\\n), no em dashes, numbers as digits. Expect to cut 10-20%.
BEATS: {json.dumps(beats, ensure_ascii=False)}
Reply JSON only: {{"beats": [{{"key": "...", "text": "..."}}], "cuts": ["short note per kind of cut you made"]}}"""
    try:
        out = llm.copy(p, 0.3, model)
        new = {x['key']: x['text'] for x in out.get('beats', []) if x.get('text')}
        for b in r['beats']:
            t = new.get(b['key'])
            if t and 0.5 * len(b['text']) < len(t) <= len(b['text']) * 1.05:   # an edit pass may only shrink a beat
                b['text'] = t
        r['kevin_cuts'] = [str(x) for x in (out.get('cuts') or [])][:12]
    except Exception:
        pass
    return r, before - sum(len(b['text'].split()) for b in r['beats'])
