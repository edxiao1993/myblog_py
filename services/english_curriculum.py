"""Fixed placement questions and the Everyday English course."""

# Each question contains a prompt, three options and the correct option index.
QUESTIONS = (
    ('“Hi, I’m Ana.” What is a natural reply?', ('It is Tuesday.', 'Nice to meet you.', 'At the station.'), 1),
    ('The sign says “Closed until Monday.” When can you come back?', ('Saturday', 'Sunday', 'Monday'), 2),
    ('“I usually walk to work, but today I took the bus.” What does the speaker usually do?',
     ('Walk to work', 'Take the bus', 'Work at home'), 0),
    ('“Could we push the meeting back an hour?” What does the speaker want?',
     ('To meet an hour earlier', 'To meet an hour later', 'To cancel the meeting'), 1),
    ('“I would have called if I’d had your number.” What happened?',
     ('They called the wrong number.', 'They called later.', 'They didn’t call.'), 2),
    ('“I can see why you’d suggest that, although I’m hesitant to commit before we see the figures.” '
     'What is the speaker communicating?',
     ('They agree to proceed now.', 'They understand the idea but want more information.', 'They reject the idea entirely.'), 1),
)

WRITING_PROMPT = (
    'A friend invites you to meet on Friday, but you are busy. Write a short reply that explains why '
    'you cannot come and suggests another time.'
)

# The objective, model example and practice prompt also provide a lesson during AI outages.
COURSE = {
    'beginner': (
        ('Introduce yourself', 'Hi, I’m Ana. I’m from Lima. Nice to meet you.',
         'You meet a new neighbor. Say hello, introduce yourself, and say where you are from.'),
        ('Ask for directions', 'Excuse me, where is the library?',
         'You are near the train station. Ask someone where the bus stop is.'),
        ('Make simple plans', 'Are you free on Saturday? Let’s meet at two.',
         'Ask a friend to meet on Sunday and suggest a time.'),
    ),
    'intermediate': (
        ('Reschedule a meeting', 'Sorry, I can’t make it at two. Would Thursday morning work for you?',
         'A coworker asks to meet on Tuesday. Explain that you are busy and suggest another time.'),
        ('Explain a problem politely', 'I ordered tea, but I received coffee. Could you check my order?',
         'You booked a quiet room, but your room faces a busy road. Explain the problem and ask for help.'),
        ('Make a recommendation', 'I’d try the train. It’s a little slower, but it’s cheaper and more comfortable.',
         'A friend asks how to get downtown. Recommend one option and explain why.'),
    ),
    'advanced': (
        ('Disagree tactfully', 'I see the appeal of an earlier launch, but I’m concerned it would leave too little time for testing.',
         'A colleague wants to skip a review to meet a deadline. Acknowledge the deadline and raise your concern.'),
        ('Negotiate a compromise', 'If we keep the original date, could we scale back what we promise to deliver?',
         'Two friends want different weekend plans. Suggest a compromise and explain what each person gains.'),
        ('Summarize a decision with caveats', 'We agreed to try the new process for a month, provided the team can track the extra work.',
         'Summarize a trial decision, state one condition, and make clear when it will be reviewed.'),
    ),
}

COURSE['beginner'] += (
    ('Order a drink', 'Could I have a small coffee, please?',
     'Order a cup of tea and ask for milk.'),
    ('Ask about a price', 'How much is this bag?',
     'Ask a shop assistant the price of a blue jacket.'),
    ('Talk about your routine', 'I get up at seven and take the bus to work.',
     'Tell someone two things you do in the morning.'),
    ('Describe your home', 'My apartment has two bedrooms and a small balcony.',
     'Describe your home in two short sentences.'),
    ('Ask for help', 'Excuse me, can you help me open this door?',
     'You cannot find your keys. Ask a friend to help you look.'),
    ('Talk about a past day', 'Yesterday I went to the park and saw an old friend.',
     'Tell a friend two things you did yesterday.'),
    ('Say what you like', 'I like swimming because it helps me relax.',
     'Tell someone one activity you like and why.'),
    ('Make a simple comparison', 'The red bag is bigger, but the blue one is cheaper.',
     'Compare two pairs of shoes using size or price.'),
    ('Give a simple instruction', 'Turn left at the bank and walk to the end of the street.',
     'Give someone two steps to get to a place you know.'),
    ('Check an opening time', 'What time does the shop close on Sundays?',
     'Ask when a library opens and closes on Saturday.'),
    ('Send a thank-you message', 'Thanks for helping me yesterday. I really appreciate it.',
     'Thank a neighbor for bringing in your package.'),
    ('Confirm a plan', 'Just checking that we’re meeting at the cafe at five.',
     'Confirm where and when you are meeting a friend tomorrow.'),
)

COURSE['intermediate'] += (
    ('Explain a delay', 'I’m running late because the train was canceled. I should be there by six.',
     'Tell a friend why you are late and when you expect to arrive.'),
    ('Ask for clarification', 'When you say next week, do you mean before or after Friday?',
     'Someone asks you to send a form soon. Ask for an exact deadline.'),
    ('Describe a change in plans', 'We were going to eat outside, but we booked a table indoors because of the rain.',
     'Explain how a canceled event changed your evening plans.'),
    ('Give advice politely', 'If I were you, I’d call ahead to check whether they have a table.',
     'A friend takes the same crowded train every morning. Suggest another option.'),
    ('Follow up on a request', 'I’m following up on the quote you said you’d send yesterday.',
     'Write a short follow-up asking when a repair estimate will be ready.'),
    ('Decline an invitation warmly', 'Thanks for inviting me. I already have plans, but I’d love to join you next time.',
     'Decline a dinner invitation and suggest meeting another day.'),
    ('Compare tradeoffs', 'The direct route saves time, but it costs twice as much.',
     'Compare two places to stay and explain which you would choose.'),
    ('Explain a misunderstanding', 'I thought we were meeting online. I can be at your office in twenty minutes.',
     'Explain why you brought the wrong document and offer a solution.'),
    ('Ask for a change to an order', 'Would it be possible to swap the fries for a salad?',
     'Ask a server to change part of your meal order and explain why.'),
    ('Give a short update', 'I’ve booked the room. I’m still waiting for two people to confirm.',
     'Update a friend on party preparations and say what is still pending.'),
    ('Describe an experience', 'I’d never cooked for so many people before, so I prepared everything the night before.',
     'Tell a friend about trying something new and what helped you manage it.'),
    ('Handle a scheduling conflict', 'I can come for the first hour, but I’ll need to leave before dinner.',
     'You are invited to two events that overlap. Explain what you can attend and when.'),
)

COURSE['advanced'] += (
    ('Qualify a recommendation', 'I’d recommend it for short stays, though the lack of a desk might be a drawback.',
     'Recommend a place to stay and explain when it might be a poor fit.'),
    ('Clarify an assumption', 'My understanding was that the estimate included delivery. Could you confirm?',
     'A quote is higher than expected. Ask what it covers and explain your original assumption.'),
    ('Explain a tradeoff', 'Taking a taxi would give us more time at the museum, but it would eat into our lunch budget.',
     'Explain the tradeoff between two travel options and suggest how to decide.'),
    ('Offer constructive feedback', 'Your opening is clear. A concrete example would make the second point easier to follow.',
     'Give a friend specific feedback on a presentation that has too many statistics.'),
    ('Express uncertainty precisely', 'The delay may be due to the weather, but the airline hasn’t confirmed the cause.',
     'Explain a service interruption, distinguishing what you know from what you suspect.'),
    ('Set a boundary tactfully', 'I can review the outline this week, but I won’t have time to edit the full draft.',
     'Someone asks for more help than you can give. Offer a specific amount of help.'),
    ('Correct a mistake diplomatically', 'Just to clarify, the booking is for Wednesday. The date in my earlier email was wrong.',
     'Correct a date you gave a group and explain how it affects their plans.'),
    ('Respond to a complaint', 'I understand why that was frustrating. We can replace the item or refund the delivery charge.',
     'A guest complains about unclear directions. Acknowledge the issue and offer a concrete fix.'),
    ('Build on someone’s idea', 'A shared checklist would help. We could also assign someone to confirm the final details.',
     'A group suggests moving an event indoors. Build on the idea with a practical improvement.'),
    ('Paraphrase and check understanding', 'So you’re happy with the price, provided we can guarantee delivery by Friday. Is that right?',
     'Summarize someone’s conditional offer and check that you understood it correctly.'),
    ('Explain an exception', 'We normally need a week’s notice, but we can make an exception if the room is still available.',
     'Explain the usual booking rule and the condition under which you can make an exception.'),
    ('Make a reasoned proposal', 'I suggest trying the new route for a week, then comparing the average travel time.',
     'Propose a short trial for a change to a shared routine and say how you would judge its success.'),
)


# Original IELTS-style prompts. Keep keys stable so learners can reopen their answers.
IELTS_PROMPTS = {
    'public-space-interview': (
        1, 'Places you visit',
        'What public place near your home do you visit most often, and what do you usually do there?',
        (),
    ),
    'public-space-cue-card': (
        2, 'A public place you enjoy',
        'Describe a public place in your town that you enjoy visiting.',
        ('Say where it is.', 'Describe what you do there.',
         'Talk about a visit you remember.', 'Explain why you like spending time there.'),
    ),
    'public-space-discussion': (
        3, 'Public spaces and cities',
        'How should growing cities decide which public spaces to build or improve?',
        (),
    ),
    'skills-interview': (
        1, 'Learning new skills',
        'What skill would you like to learn, and how would you get started?',
        (),
    ),
    'skills-cue-card': (
        2, 'A skill you learned',
        'Describe a useful skill you learned outside school or work.',
        ('Say what the skill was.', 'Explain how you learned it.',
         'Describe something you found difficult.', 'Explain when you use it now.'),
    ),
    'skills-discussion': (
        3, 'How adults learn',
        'How can communities make it easier for adults to learn practical skills?',
        (),
    ),
}


# Word, definition, example, and a sentence to complete with the exact word.
VOCABULARY = {
    'beginner': (
        ('borrow', 'To use something that belongs to someone else and give it back later.',
         'May I borrow your pen?', 'Can I ___ your umbrella until tomorrow?'),
        ('quiet', 'Making little or no noise.',
         'The room was quiet after everyone left.', 'Please be ___ while the baby is sleeping.'),
        ('repair', 'To fix something that is broken.',
         'Can you repair this bicycle?', 'Dad will ___ the broken chair this weekend.'),
        ('enough', 'As much or as many as you need.',
         'We have enough chairs for everyone.', 'Do you have ___ money to buy the ticket?'),
    ),
    'intermediate': (
        ('convenient', 'Easy to use or well suited to your plans.',
         'The bus stop is in a convenient location.', 'Is tomorrow a ___ time for you to meet?'),
        ('reliable', 'Able to be trusted to work well or keep a promise.',
         'A reliable alarm clock helps me get to work on time.', 'We need a ___ car for the long journey.'),
        ('afford', 'To have enough money for something.',
         'We cannot afford a bigger apartment yet.', 'Can you ___ a new laptop this year?'),
        ('consider', 'To think about something carefully before deciding.',
         'We should consider taking the train.', 'Please ___ all your options before you decide.'),
    ),
    'advanced': (
        ('nuance', 'A small but important difference in meaning, feeling, or expression.',
         'The translation captured every nuance of her reply.',
         'The summary missed a subtle ___ in the speaker’s argument.'),
        ('plausible', 'Seeming reasonable or likely enough to be true.',
         'She gave a plausible explanation for the delay.', 'That is a ___ explanation, but we still need evidence.'),
        ('mitigate', 'To make a harmful situation less severe.',
         'Planting trees can mitigate the effects of extreme heat.',
         'The new drainage system will help ___ the risk of flooding.'),
        ('discrepancy', 'A difference between two figures or statements that should agree.',
         'An audit revealed a discrepancy in the accounts.',
         'We found a ___ between the invoice and the amount paid.'),
    ),
}
