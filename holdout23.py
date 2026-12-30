"""X288 2.3 evaluation requests. Use only the prompt field for inference."""

_MATH = """47|My piggy bank held 86 coins. I took out 25 coins on Friday and 14 on Sunday. How many coins are still in it?
33|A ranger spotted 21 deer in a meadow and 12 more than that in the woods. How many deer did she spot in the woods?
55|The last 8 runners have just finished a race. If 47 runners had already finished and nobody dropped out, how many started?
18|Our class made 45 paper cranes. We hung 9 in each of three windows. How many are still waiting to be hung?
27|A ferry has 72 life jackets. There are 39 passengers and 6 crew members. If everyone takes one, how many jackets remain?
0|A keeper put 24 peaches into four equal piles. The parrots ate every pile. How many peaches were left?
12|I was 19th in line for a concert. Seven people ahead of me left and no one else moved past me. What is my new position?
29|An art fair sold tickets numbered consecutively from 117 through 145. Counting both end tickets, how many were sold?
14|A box office gives me 2 dollars in change from a 20 dollar bill after I buy a programme for 4 dollars and a ticket. What did the ticket cost in dollars?
54|A fruit stall sells apricots in bags of 6 for 3 dollars per bag. How many apricots will 27 dollars buy?
110|I paid 8 dollars for a sandwich and a drink. The sandwich cost 690 cents. What was the price of the drink in cents?
17|A taxi fare includes a 5 euro starting charge and 2 euros per kilometre. The trip costs 39 euros. How many kilometres did we travel?
125|My knitting club earned 180 pounds selling scarves. We spent 43 pounds on yarn and 12 on labels. What was our profit in pounds?
36|A 4 week bus pass costs 52 euros. Buying the same trips separately would cost 22 euros each week. How many euros would the pass save over those weeks?
9|A chocolate bar costs 85 cents. How many whole bars can I buy with 8 dollars?
56|I earn 12 dollars an hour for the first 3 hours of a shift and 20 dollars for the fourth hour. What is my pay in dollars for the 4 hours?
50|Our train was due at 13:47 but arrived at 14:37. How many minutes late was it?
14|A dance performance begins at 7 pm. We arrive at 18:31 and spend 15 minutes collecting tickets. How many minutes until the performance starts?
80|A documentary runs from 20:05 to 21:40 with a quarter of an hour of adverts. How many minutes of actual documentary are there?
15|Two friends live 3 hours apart by time zone. Kai is 3 hours ahead of Eva. If Eva's clock shows 12:00 noon, what hour does Kai's 24 hour clock show?
6|A campsite charges by the night. We check in on July 28 and check out on August 3 of the same year. How many nights do we pay for?
18|A ferry takes 42 minutes to cross and leaves each shore on the hour. How many minutes does it wait after arriving before the next departure?
21|I swim on Monday, Wednesday and Friday every week. How many times will I swim over seven complete weeks?
8|A watch loses 30 seconds every hour. How many minutes behind will it be after 16 hours if it starts on time?
54|A class collected 90 cans for recycling. Sixty percent were aluminium. How many aluminium cans did they collect?
216|A small town has 240 streetlights. Ten percent are out of order. How many still work?
50|A store sold 35 of its 70 umbrellas. What percentage of its umbrellas did it sell?
160|A local newspaper added 40 subscribers, a 25 percent increase. How many subscribers were there before the increase?
66|A club adds a 10 percent booking fee to a 60 dollar day trip. What is the final price in dollars?
40|A game originally cost 50 dollars. The price fell first by 10 percent and then by another 5 dollars. What is the new price in dollars?
42|A new orchard has 72 trees. One quarter are plums and one sixth are cherries. All the others are apple trees. How many apple trees are there?
16|I have read three fifths of a 40 page comic. How many pages do I have left?
17|A coach wants to split 51 players into three teams of equal size. How many players will be on each team?
7|A minibus can carry 9 passengers in addition to the driver. How many minibuses are needed for 56 passengers?
4|A jeweller has 100 pearls. How many pearls will be left after making as many 16 pearl bracelets as possible?
18|Purple paint is made from 5 parts red to 3 parts blue. How many litres of blue paint are in 48 litres of this mixture?
28|Two friends share 49 stickers. Maya gets 7 more stickers than Ali. How many does Maya get?
24|A crate of 144 jars fills 6 identical shelves exactly. How many jars fit on one shelf?
40|A photographer takes 3 pictures of each of 16 families. She discards 8 pictures and keeps the rest. How many pictures does she keep?
6|A costume needs 3 metres of fabric and 2 brass buttons. We have 21 metres of fabric and 13 buttons. How many complete costumes can we make?
35|A rectangular vegetable patch measures 9 metres by 5 metres. A shed covers 10 square metres inside it. How many square metres are left for planting?
48|A regular hexagon has sides 8 cm long. How many centimetres of string will go exactly once around its edge?
18|A triangle has an area of 63 square cm and a base of 7 cm. What is the perpendicular height in cm?
8|A cube has a volume of 512 cubic centimetres. What is its edge length in centimetres?
130|Two adjacent angles form a straight line. One is 50 degrees. How many degrees is the other?
300|An athlete completes 5 laps of a rectangular track measuring 20 metres by 10 metres. How many metres does the athlete run?
325|A bag weighs 1 kg when full of flour. After some flour is used the bag weighs 675 grams. How many grams of flour were used?
45|A builder stacks 15 identical bricks, each 3 cm thick, with no gaps or mortar. What is the stack height in cm?
14|A musician practises for 10, 20, 15 and 11 minutes on four days. What is the average practice time per day in minutes?
16|Five buses arrive 19, 8, 24, 16 and 12 minutes late. What is the median delay in minutes?
9|A baker sold 8, 11, 9, 7 and 9 pies on five successive days. Which daily number of pies sold occurred most often?
17|A diving bird moves from 12 metres above sea level to 5 metres below it. What vertical distance does it cover in metres?
15|Six schools enter a debating league. Each school debates every other school exactly once. How many debates are held?
24|A flag has three stripes. Each stripe must be a different colour. With four colours available, how many flags can I make if stripe order matters?
63|I fill a display in six rows. The first row has one shell and every row after that has twice as many as the previous row. How many shells do I use?
46|On a houseboat the lowest deck has 10 windows. Each higher deck has one more than the deck below. How many windows are there across four decks?
45|A runner covers 300 metres every minute at a steady pace. How many seconds does it take to cover 225 metres?
64|A delivery van averaged 48 km per hour for 80 minutes. How many kilometres did it travel?
12|My camera card holds 900 megabytes. I have already used 600 megabytes. How many more photos of 25 megabytes each will fit?
10|A lift starts on floor 3, rises 12 floors, goes down 7 floors and rises 2 more. Which floor is it on now?
21|A sister is 6 years older than her brother. Their ages total 36 years. How old is the sister in years?
19|I multiply a number by 3, add 4 and get 61. What number did I start with?
10|A petting farm has only goats and ducks. There are 20 animals with 70 legs altogether. How many legs belong to the ducks?
36|At a festival each brass band has 9 players and each string ensemble has 12 players. What is the smallest positive number of players that could form either type of group with nobody left over?"""

_CODING = """A Python list contains a few None values mixed with numbers. How do I remove just the None values and keep zeros?
Write a SQL query that returns the earliest order date for each shop. My table is orders(shop_id, placed_at).
What is the simplest CSS rule to make a square avatar appear round?
Show how to use JavaScript to check if a string begins with a capital A.
How do I read a JSON file into a Python dictionary with the standard library?
I made a local Git branch for an experiment. Which command shows the branch I am currently on?
Suggest a test that would catch a bug in a function that converts Celsius to Fahrenheit.
I need an HTML link that jumps to the shipping section on the same page. Show both ends.
Explain why a browser might still show my old logo after I replaced the file.
In Python, how can I loop over consecutive pairs in a list without losing the overlapping pairs?
Give an example of a REST endpoint for retrieving the comments under a single article.
Suggest two column names that clearly distinguish the creation time and last edit time of a record.
What is the purpose of GROUP BY in SQL? Use a library catalogue as an example.
Write a TypeScript function signature for a callback that accepts a filename and returns nothing.
What information should an accessible form error give when someone enters an invalid date?
Show a Java switch expression that maps the numbers 1 and 2 to Monday and Tuesday with a sensible default.
Explain the difference between a local variable and a global variable to a new programmer.
How do I export a Python list of dictionaries to CSV with column headings?
Write a shell command that counts lines containing the word warning in a text log.
I want a Python set containing only the letters common to two strings. What expression should I use?
How can I see the last five Git commit messages in a compact list?
Give me a useful comment for a retry loop that waits longer after each failure.
Why would a database reject two users with the same email address? Explain the relevant constraint.
Show how to centre a short heading horizontally with CSS.
Can you give me a small C example that swaps the values of two integers using a third variable?
What does a debugger breakpoint let me inspect during a loop?
How can I sum the values for each key shared by two Python counters?
Write a sample YAML entry for a feature flag called compact_view that defaults to false.
How do I escape a double quote inside a JSON string?
My Python generator is empty when I loop over it a second time. Why?
Draft a concise bug report title for a mobile menu that stays open after navigation.
What is recursion? Use counting the files in nested folders as an example."""

_CHAT = """I left my blue water bottle at the gym. Help me ask the reception team if anyone has handed it in.
Suggest a small homemade gift for a neighbour who taught me to bake bread.
Write a gentle reminder to return borrowed board games to the community room.
Describe a city just after the first snow of winter in one sentence.
How can I explain why a puddle disappears on a sunny day to a young child?
Give me two ideas for a packed lunch using leftover roasted vegetables.
What is a polite way to ask someone on a train to lower the volume of their headphones?
Write a cheerful opening for an email about a weekend beach cleanup.
How can I keep loose recipes from getting messy while I cook?
Give me a question to ask a wildlife photographer about working in bad weather.
Invent a short rhyme to help a child remember where to put their shoes.
I have a drawer of old maps. Suggest a craft project that uses one of them.
Draft a text inviting a friend to join me at a Saturday farmers market.
What is the difference between a harbour and a bay in everyday language?
I need to apologise for forgetting to return a friend's umbrella. Keep it casual.
Suggest a quiet guessing game to play on a long car journey.
Give me a title for a photo exhibition about people opening their shops at dawn.
What should I mention when recommending a walking trail to someone new to the area?
Write a note thanking the backstage crew after our school play.
My desk is crowded with papers. Give me a simple way to sort them into three piles.
Describe the sound of a busy kitchen without using the word noisy.
How could I make breakfast feel special for someone starting a new job today?
What should I ask a local history group before donating some old postcards?
Write a short notice that the sports hall entrance has moved to the side gate.
Why are the days longer in summer? Explain without technical terms.
Help me ask a park volunteer whether dogs are allowed on the guided walk.
Make up a funny name for a very serious looking orange cat.
What makes a useful subject line for an email about a change of venue?
Write the first line of a fantasy story about a staircase that appears only on Fridays.
Suggest a tidy way to hang children's drawings on a fridge with only two magnets.
Give me an interview question for a baker who works through the night.
Help me reassure a nervous friend who is about to sing on stage for the first time."""


def cases():
    rows = []
    for i, line in enumerate(_MATH.splitlines(), 1):
        key, question = line.split("|")
        rows.append(
            dict(
                id=f"M23-{i:02}",
                category="Math",
                prompt=question + " Reply with the integer alone.",
                expected=key,
            )
        )
    for label, prefix, text in (("Coding", "C23", _CODING), ("Conversation", "D23", _CHAT)):
        for i, prompt in enumerate(text.splitlines(), 1):
            rows.append(dict(id=f"{prefix}-{i:02}", category=label, prompt=prompt, expected=None))
    return rows
