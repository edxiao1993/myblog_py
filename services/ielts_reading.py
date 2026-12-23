"""Original Academic Reading practice material. The case studies are fictional."""

FACTS = 'Choose TRUE if the statement agrees with the passage, FALSE if it contradicts it, or NOT GIVEN if there is insufficient information.'
VIEWS = 'Choose YES if the writer agrees, NO if the writer disagrees, or NOT GIVEN if the writer’s view is unclear.'
WORD = 'Complete each sentence with ONE WORD ONLY from the passage.'
CHOICE = 'Choose the correct answer.'
MATCH = 'Which paragraph contains this information? You may use a letter more than once.'

# Each group contains instructions, shared choices, and (question, key) pairs.
PASSAGES = [
    ('The second life of a swimming pool', '''When the last swimmer climbed out of Northbridge Baths on a Friday evening in March, the future of the building was still uncertain. The council had opened a larger pool near the railway station, and there was no money to run two. A housing association had expressed an interest in the site but wanted to start with an empty plot. Then a local gardener asked a question at a public meeting. If the old pool could keep water in, might it not also make a good place to grow things that needed very little water at all?

The gardener, May Ellis, had been trying to find space for a collection of plants from dry regions. Several schools in the district kept small collections on classroom windowsills. During the summer holidays, teachers took the pots home in their cars. Some of the larger specimens had become almost impossible to move, and a surprising number suffered from the kindness of neighbours who watered them daily. Ellis proposed bringing the plants together under the glass roof of the baths. Schools would retain ownership and could borrow specimens for particular lessons.

An initial inspection produced mixed news. The roof, replaced only eight years earlier, needed nothing more than a thorough wash. Below it, however, the white tiles reflected so much sunlight that a visitor standing at the deep end could scarcely see the opposite wall. More seriously, the waterproof lining of the pool would trap any excess water around the roots. Drilling through the base was ruled out because a service tunnel carrying electricity cables ran directly beneath it.

A solution came from the theatre next door. Its technicians regularly built temporary stages on adjustable steel legs, allowing a level surface to be constructed over a sloping floor. They suggested supporting a series of shallow planting beds in the same way. Water passing through the beds would fall into gutters and flow towards a small pump at the deep end. The pump would lift it into a storage tank for reuse. A narrow gap between each pair of beds would allow staff to examine the equipment without disturbing the plants.

Before ordering the steel, volunteers built a wooden model of one bed at full size. They invited a class of nine-year-olds to try planting it. The children standing along the sides could reach the centre easily, but those at either end could do little except watch. Rather than reduce the width of every bed, Ellis introduced a curved recess at each end. The change cost a little planting space but meant that a whole class could work together. The model was later dismantled and its timber made into benches.

Controlling the temperature proved less straightforward. On clear winter days the air near the roof was warm even when staff at floor level needed coats. Fans originally installed to remove steam were turned round to push the warmer air downwards. In summer the same fans were returned to their original setting. To reduce glare, volunteers hung strips of unbleached cotton above the brightest areas. Unlike a permanent coating on the glass, the strips could be moved as the angle of the sun changed through the year.

Today the old changing rooms house a workshop and a small library. Visitors receive a pencil and a sheet of paper at the entrance rather than a printed guide. They are encouraged to draw the outline of a leaf, then look for a similar shape on a plant from another continent. Only after making a pair do they consult the labels, which give details of rainfall in each plant’s natural habitat. The exercise often prompts a discussion about why unrelated species sometimes develop remarkably similar features.

For Ellis the most useful measure of success is a rather ordinary notebook kept beside the exit. Teachers record which specimens they would like to borrow and when they plan to return them. In the first term most requests came from science departments. By the following spring, art teachers were asking for plants with unusual shadows and a mathematics class had reserved several examples of spiral growth. The collection, once dispersed for the convenience of its keepers, now travels by design.''', [
        (FACTS, ('TRUE', 'FALSE', 'NOT GIVEN'), [
            ('The replacement swimming pool was already in use when the old baths closed.', 'TRUE'),
            ('The housing association intended to convert the existing building into homes.', 'FALSE'),
            ('Ellis taught at one of the schools that kept plants.', 'NOT GIVEN'),
            ('Some plants were damaged by being given too much water.', 'TRUE'),
            ('Schools were expected to give up ownership of their plants.', 'FALSE'),
            ('The original manufacturer carried out the roof inspection.', 'NOT GIVEN'),
        ]),
        (WORD, (), [
            ('A tunnel containing electrical ___ made it unsafe to drill into the pool.', 'cables'),
            ('The design of the beds was inspired by temporary ___ used in a theatre.', 'stages'),
            ('Water drains into ___ before reaching the pump.', 'gutters'),
            ('To improve access, Ellis added a curved ___ to both ends of each bed.', 'recess'),
            ('The wood from the prototype was reused to make ___.', 'benches'),
            ('Movable strips of ___ protect visitors from reflected light.', 'cotton'),
            ('Visitors can find information about local ___ on the plant labels.', 'rainfall'),
        ]),
    ]),
    ('Listening for a river', '''A  To a person standing on a bridge, a river in flood can sound like a single continuous roar. Put a microphone beneath the surface, however, and a much more complicated pattern emerges. There is a low rumble, interrupted by clicks that sometimes arrive in clusters and sometimes cease for minutes at a time. For a group of engineers working in the Alder valley, these interruptions were initially a nuisance. They had set out to record the noise made by water passing through the gates of a small power station. In the end it was the clicks that occupied them for the next four years.

B  A possible explanation presented itself during a visit to a shallow tributary. Here the water was clear enough for the engineers to see individual stones rocking in the current. Occasionally one broke free and struck another further downstream. Each impact coincided with a sharp sound in the headphones. If such sounds could be counted, the team reasoned, it might be possible to estimate the quantity of material moving along the bottom of a river without having to catch any of it.

C  Conventional measurement involves lowering a metal frame fitted with a strong bag onto the river bed. After a fixed interval the frame is raised and the contents weighed. The procedure is repeated at several points across the channel. Apart from the danger of handling heavy equipment in fast water, there is a problem of timing. A bag left in place for two minutes may happen to intercept a large group of stones, while another deployed immediately afterwards collects nothing. Extending the sampling period is not always practical: once the bag is full it begins to divert the very material it is supposed to collect.

D  The first trials took place in a laboratory channel with transparent walls. A belt delivered gravel at a known rate while cameras recorded its progress from the side. At first the number of clicks rose neatly in proportion to the amount of gravel supplied. Beyond a certain point, however, the recorded count actually fell. The films showed that stones were still colliding. The difficulty lay in the software, which treated several impacts in rapid succession as a single long event. Measuring the total energy of the sound over a minute, rather than counting separate impacts, largely overcame this difficulty.

E  Transferring the technique outdoors brought a different surprise. Two instruments placed just a few metres apart gave consistently different results even when the researchers exchanged the instruments themselves. A survey revealed a shelf of solid rock beneath one location and a thick layer of sand beneath the other. The sand absorbed much of the sound that reached it, whereas the rock reflected it. A single formula relating sound energy to the weight of moving gravel was therefore unlikely to work throughout the catchment. Each monitoring point would need its own set of comparison measurements.

F  To obtain these, the team enlisted members of a local canoe club. Their task was not to venture onto the river during floods but to photograph exposed gravel banks from marked positions whenever the water was low. A measuring pole visible in every photograph provided a scale. From overlapping views the researchers constructed models of the banks before and after each flood. Changes in volume could then be compared with the acoustic record. The method missed stones that passed straight through the study area, so it was used alongside occasional collections with the traditional bags rather than as a substitute for them.

G  The most enthusiastic users of the resulting data have been responsible for maintaining a canal that takes water from the Alder. Gravel entering the canal accumulates just inside its entrance, where removing it requires a costly interruption to boat traffic. Previously the entrance was closed whenever the river reached a particular height. The recordings revealed that most gravel often travelled early in a flood, well before the highest water arrived. On some occasions the river remained high for days after the bed had fallen silent. By adjusting the timing of closures, staff could keep the canal open for longer without admitting additional gravel.

H  Whether the same approach will help on rivers carrying mainly fine particles remains uncertain. In a preliminary experiment, grains of silt produced signals too weak to distinguish from the noise of bubbles. The team is now exploring a reversal of its original procedure. Instead of waiting for particles to make a sound, the researchers send a brief pulse across the channel and examine how much of it reaches the opposite bank. The equipment is more expensive, but it may reveal movements that even the most sensitive passive listener would miss.''', [
        (MATCH, tuple('ABCDEFGH'), [
            ('A practical benefit for people managing a transport route', 'G'),
            ('A mistaken interpretation of simultaneous sounds by a computer program', 'D'),
            ('An observation linking a visible movement to a particular noise', 'B'),
            ('An explanation of why a measuring device can alter what it measures', 'C'),
            ('Evidence that the material beneath a sensor affects its readings', 'E'),
            ('The use of images supplied by a recreational group', 'F'),
        ]),
        (CHOICE, (), [
            ('What did the engineers originally plan to study?', 'C', ('The depth of a tributary', 'The speed of gravel', 'Noise at a power station', 'Damage to a bridge')),
            ('Why did the team change the way it analysed laboratory recordings?', 'B', ('The cameras were unreliable.', 'Individual impacts became hard to separate.', 'The gravel supply ran out.', 'The channel walls vibrated.')),
            ('What did swapping the instruments help the team establish?', 'D', ('An instrument needed repair.', 'The current changed direction.', 'Both sites had identical beds.', 'The discrepancy was linked to location.')),
            ('Why were traditional bags still needed?', 'A', ('Some material left no trace on the banks.', 'The volunteers refused to take photographs.', 'The measuring pole moved.', 'The river never fell low enough.')),
        ]),
        (WORD, (), [
            ('A ___ in the photographs indicated the size of features on the banks.', 'pole'),
            ('The earlier decision to close the canal depended on the river’s ___.', 'height'),
            ('The sound of ___ masked the signals produced by silt.', 'bubbles'),
        ]),
    ]),
    ('What does a map leave out?', '''A visitor leaving a railway station asks for directions to the museum. One resident draws a line down the middle of a scrap of paper, adds a cross for a church and marks the second turning beyond it. Another offers a beautifully printed plan showing every building in the district. We are accustomed to describing the sketch as a poor substitute for the plan. Yet if the visitor has five minutes before the museum closes, it is by no means obvious which piece of paper we should recommend. The question is not simply how much information each contains, but what work remains for the reader to do.

Consider the apparently modest achievement of the first resident. To draw that line, she must have decided that a gentle bend in the road was unlikely to be mistaken for a turning. She has also judged that the church will be visible from the direction of approach and that the visitor will recognise it. These are substantial claims about the world. The printed plan makes fewer such commitments, leaving the stranger to discover which of several impressive buildings is a useful landmark. In this sense the sketch may embody more local knowledge precisely because it displays less detail.

It would be a mistake, however, to conclude that removing information invariably improves a map. Suppose the church is hidden behind scaffolding. The sketch now offers no means of recovering from a missed turn, whereas the printed plan supplies a dozen alternative clues. What looked like unnecessary detail has become a reserve of possibilities. Its value depends not on the journey that the designer expects but on the range of departures from that journey that a traveller may reasonably make.

A comparison with written instructions helps to clarify the distinction. A recipe that specifies exactly how many minutes to bake a loaf may seem more helpful than one that describes the colour of the crust. In an unfamiliar oven, the description can be the better guide. It gives the cook a way of testing whether the process is going as expected. A useful street map similarly allows its reader to check an assumption before the cost of a mistake becomes excessive. A second landmark just beyond a turning, for example, tells the walker who reaches it that it is time to go back.

Digital navigation appears to have settled the matter by making additional information available on demand. A traveller can enlarge a small area or ask for a different route. But the ability to request information is valuable only if one knows when to exercise it. A screen that continually centres on the traveller can conceal the fact that a destination is only a short walk from a familiar square. No instruction has been wrong, and yet an opportunity to connect two previously separate pieces of knowledge has been lost.

One response is to insist that everyone should study an overview before setting out. This strikes me as an unnecessarily rigid prescription. A nurse arriving for a single shift at an unfamiliar hospital may have excellent reasons to prefer a sequence of unambiguous directions. Someone about to spend three years studying on the same site has a different interest. For the student, a small investment in understanding how the buildings relate to one another may pay for itself many times over. The important distinction here is not between two kinds of people but between two time horizons. Tomorrow the nurse may be the student.

These considerations suggest a weakness in the way competing designs are often assessed. Imagine that volunteers are assigned different maps and timed as they walk to a particular building. The quickest group is declared to have received the best map. Such a trial can answer a perfectly sensible question about first visits. It cannot tell us which group would find its way back without assistance a week later, or which would cope best if an entrance were unexpectedly locked. Those outcomes require separate tests. There is no reason to assume that the ranking would remain unchanged.

Rather than demand a single design that excels on every measure, we might ask designers to make the purpose of each view explicit. A route intended for immediate use could include a few carefully chosen checks and an easy way to see how it fits into the wider district. An overview intended for exploration could indicate where its simplifications make it unsuitable for precise directions. Neither would need to apologise for what it left out. The real failure occurs when a map quietly transfers a difficult judgement to a reader who has no reason to suspect that a judgement is required.''', [
        (VIEWS, ('YES', 'NO', 'NOT GIVEN'), [
            ('The printed plan is clearly the better choice for a visitor in a hurry.', 'NO'),
            ('A simple sketch may reflect considerable knowledge of the area.', 'YES'),
            ('Residents generally prefer to give directions verbally.', 'NOT GIVEN'),
            ('Extra detail can be useful when a traveller goes off course.', 'YES'),
            ('The ability to zoom in solves all the problems of digital navigation.', 'NO'),
            ('Most hospital staff receive maps before their first shift.', 'NOT GIVEN'),
            ('A timed first visit is sufficient to judge how well a map supports later recall.', 'NO'),
        ]),
        (CHOICE, (), [
            ('Why does the writer mention scaffolding?', 'B', ('To explain a building technique', 'To challenge an assumption behind the sketch', 'To recommend updating printed maps daily', 'To show why roads bend')),
            ('What is the purpose of the example of baking bread?', 'D', ('To compare two types of oven', 'To show that timing is always misleading', 'To argue for shorter recipes', 'To illustrate the value of checking progress')),
            ('What might a constantly centred display prevent users from noticing?', 'A', ('A link with a place they already know', 'The distance they have walked', 'An incorrect street name', 'The speed of their movement')),
            ('Why does the writer compare the nurse and the student?', 'C', ('To contrast their spatial skills', 'To criticise hospital signs', 'To show how future use affects present needs', 'To recommend a compulsory tour')),
            ('What change to map evaluation does the writer suggest?', 'B', ('Use only experienced walkers.', 'Test different outcomes independently.', 'Avoid timing journeys.', 'Let volunteers select their maps.')),
            ('What should an overview designed for exploration make clear?', 'A', ('The limits of its accuracy for navigation', 'The cost of producing it', 'The most popular destination', 'The age of each building')),
            ('Which title best summarises the writer’s argument?', 'D', ('Why paper maps should replace screens', 'The decline of local knowledge', 'The case for including every detail', 'Choosing information to suit the journey')),
        ]),
    ]),
]


EXPLANATIONS = [
    'The council had already opened the larger pool near the station.',
    'The association wanted an empty plot, not a converted building.',
    'Ellis is described as a gardener. No teaching position is mentioned.',
    'Neighbours watered dry-region plants daily, which harmed some of them.',
    'The schools would retain ownership and borrow plants for lessons.',
    'The inspection findings are given, but the inspector is not identified.',
    'Electricity cables ran through the service tunnel below the pool.',
    'The technicians adapted the adjustable legs used for temporary stages.',
    'Gutters carry drainage water towards the pump.',
    'A curved recess lets children reach the bed from either end.',
    'The volunteers turned the wooden model into benches.',
    'Unbleached cotton strips cut glare and could be moved seasonally.',
    'The labels describe rainfall in each plant’s natural habitat.',
    'G describes how canal staff shortened closures without admitting more gravel.',
    'D explains that software merged rapid impacts into one long event.',
    'B links each visible collision in clear water to a sound in the headphones.',
    'C explains that a full sampling bag diverts incoming material.',
    'E compares sound absorption by sand with reflection by rock.',
    'F describes canoe club members photographing exposed gravel banks.',
    'A says the engineers originally wanted to record water passing through power station gates.',
    'D shows why overlapping clicks made individual impacts hard to count.',
    'E says exchanging instruments did not change the difference between sites.',
    'F notes that photographs missed stones that passed straight through the area.',
    'F identifies the measuring pole as the scale in the photographs.',
    'G says the canal originally closed at a particular river height.',
    'H says noise from bubbles obscured the weak signals from silt.',
    'The opening paragraph explicitly questions which map is better when time is short.',
    'The sketch reflects local judgements about landmarks and turns.',
    'The two examples do not establish a general preference for verbal directions.',
    'Extra landmarks help a walker recover after missing a turn.',
    'Zooming only helps readers who know when to request more information.',
    'The nurse is a hypothetical example, not evidence about how staff receive maps.',
    'The writer calls for a separate test of unaided navigation a week later.',
    'Scaffolding could hide the church that the sketch assumes is visible.',
    'Crust colour lets a cook check progress rather than rely solely on elapsed time.',
    'The centred screen can hide the destination’s proximity to a familiar square.',
    'The nurse and student expect to use the same site for different lengths of time.',
    'The writer argues that first visits, recall and detours need separate tests.',
    'The overview should identify where simplifications make precise directions unreliable.',
    'The writer recommends choosing details according to the purpose of the journey.',
]


def reading_test(answers=None, passages=PASSAGES, passage=0, explanations=EXPLANATIONS):
    sections = []
    number = score = 0
    for index, (title, text, groups) in enumerate(passages, 1):
        if passage and index != passage:
            number += sum(len(questions) for _, _, questions in groups)
            continue
        tasks = []
        for instruction, choices, questions in groups:
            items = []
            for prompt, key, *options in questions:
                number += 1
                name = f'q{number}'
                item = dict(number=number, name=name, prompt=prompt,
                            choices=list(zip('ABCD', options[0])) if options else [(c, c) for c in choices])
                if answers is not None:
                    answer = answers.get(name, '').strip()[:80]
                    correct = answer.casefold() == key.casefold()
                    score += correct
                    item.update(answer=answer, key=key, correct=correct)
                    if passage and explanations:
                        item['explanation'] = explanations[number - 1]
                items.append(item)
            tasks.append((instruction, items))
        sections.append((title, text.split('\n\n'), tasks))
    return sections, score if answers is not None else None


def serialize_reading_test(test_id, sections, passage, score=None):
    passages_payload = []
    total_questions = 0
    for passage_number, (title, paragraphs, tasks) in enumerate(sections, start=passage):
        tasks_payload = []
        for instruction, items in tasks:
            items_payload = []
            for item in items:
                total_questions += 1
                entry = {
                    'number': item['number'],
                    'name': item['name'],
                    'prompt': item['prompt'],
                    'input_type': 'choice' if item['choices'] else 'text',
                    'choices': [{'value': value, 'label': label} for value, label in item['choices']],
                }
                if score is not None:
                    entry.update(
                        answer=item['answer'],
                        correct_answer=item['key'],
                        explanation=item.get('explanation'),
                        correct=item['correct'],
                    )
                items_payload.append(entry)
            tasks_payload.append({
                'instruction': instruction,
                'first_question': items[0]['number'] if items else 0,
                'last_question': items[-1]['number'] if items else 0,
                'items': items_payload,
            })
        passages_payload.append({
            'number': passage_number,
            'title': title,
            'paragraphs': paragraphs,
            'tasks': tasks_payload,
        })

    payload = {
        'test_id': test_id,
        'mode': 'practice',
        'time_limit_seconds': 1200,
        'total_questions': total_questions,
        'passages': passages_payload,
    }
    if score is not None:
        payload['score'] = score
    return payload
