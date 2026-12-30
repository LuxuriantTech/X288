"""X288 2.1 English evaluation requests. Send only the prompt field to the model."""

_SUFFIX = " Reply with the integer alone."

# Each line is a separate problem. The leading field is private to the scorer.
_MATH = """27|A pond had 38 ducks. Twelve flew away and one came back. How many ducks are on the pond now?
14|Nia has 43 postcards, which is 29 more than Ben has. How many postcards does Ben have?
81|After giving away 17 marbles, Ken still had 64. How many did he start with?
23|The red kite rose 46 metres while the blue one rose half as far. By how many metres did the red kite rise farther?
0|A shelter had 19 puppies and 6 kittens. Families adopted every puppy. How many puppies still need homes?
37|Lina reads from page 84 through page 120, including both pages. How many pages does she read?
31|On a bus with 50 seats, 28 passengers were riding. At the next stop 6 got off and 9 got on. How many passengers are aboard?
52|Evan scored 16 points. Jo scored 4 more than Evan and Pat tied Evan. What was their combined score?
35|Five identical pears cost 175 cents in total. What is the price of one pear in cents?
12|I paid 50 dollars for a 26 dollar helmet and two identical bells. How many dollars did each bell cost?
65|A kayak rental costs 9 dollars to start and 7 dollars per hour. How many dollars does an 8 hour rental cost?
340|I buy three stamps at 55 cents each and pay with 505 cents. How many cents should I get back?
18|One pass costs 42 dollars. Six individual rides cost 10 dollars apiece. How many dollars does the pass save me on six rides?
48|The florist sold a bouquet for 75 dollars. Flowers cost 21 dollars and wrapping cost 6. With no other costs, what was the profit in dollars?
10|A school has 94 dollars to buy paint at 9 dollars per tin. What is the greatest number of tins it can afford?
36|Six muffins sell for 9 dollars. At the same unit price, what would two dozen muffins cost in dollars?
45|Choir rehearsal ended at 18:20 after starting at 17:25. The singers took a 10 minute break. How many minutes did they sing?
15|My alarm went off at 06:45. I needed 35 minutes to get ready and 25 minutes to walk to school. How many minutes early was I for 08:00?
95|A night ferry leaves at 23:40 and docks at 01:15 the next day in the same time zone. How long is the crossing in minutes?
7|A bell rings every 5 minutes, starting at noon. How many times does it ring from noon through 12:30 inclusive?
13|An oven timer was set for 40 minutes. It has already run for 27 minutes. How many minutes are left?
85|The first race took 1 minute 42 seconds. The winner of the second race was 17 seconds faster. How long did the second race take in seconds?
22|A clock gains 2 minutes each day. It was set correctly 11 days ago. How many minutes fast is it now?
4|The film starts at 14:50. Each trailer lasts 3 minutes. How many complete trailers fit between 14:38 and the start?
24|Of 80 students, 30 percent cycle to class. How many students cycle?
90|A club with 75 members grows by 20 percent. How many members does it have after the increase?
150|The library has lent out 60 percent of its atlases. If 60 atlases remain on the shelf, how many does it own?
35|A player scored on 14 of 40 shots. What percentage of the shots went in?
6|A lake level dropped from 200 centimetres to 188 centimetres. By what percentage did it fall?
55|A quiz score rose from 40 percent to 95 percent. How many percentage points did it rise?
15|A farmer sold three quarters of 60 melons. How many melons did the farmer keep?
8|A jar holds 30 beads. Two fifths are white and one third are black. The rest are yellow. How many are yellow?
18|A scout group shared 126 dates equally among 7 tents. How many dates went to each tent?
6|Twenty children are coming to a picnic. Each picnic basket serves 4 people. Including the 3 adult helpers, how many baskets are needed?
5|With 47 buttons, how many buttons are left over after making as many identical sets of 6 as possible?
11|A baker packs 72 rolls into bags of 6 and puts one full bag aside for lunch. How many full bags are for sale?
21|The ratio of oak trees to pine trees is 3 to 5. There are 56 trees in all and no other species. How many are oaks?
32|For each 3 cups of rice, a chef uses 4 cups of water. How many cups of water go with 24 cups of rice?
9|A puzzle has 108 pieces. Al places 4 pieces per minute and Bo places 8. Working together at those rates, how many minutes do they need?
12|Two ropes are 36 and 48 metres long. What is the longest whole number of metres per piece if both are cut into equal pieces with no waste?
96|A rectangular poster measures 12 cm by 9 cm. A sticker covers 12 square cm of it. How many square cm are still visible?
14|A square playground has a perimeter of 56 metres. How long is one side in metres?
60|A triangular sail has a base of 15 metres and a perpendicular height of 8 metres. What is its area in square metres?
24|How many cubes with sides of 1 cm fit exactly inside a box whose inside dimensions are 2 cm by 3 cm by 4 cm?
16|A straight path is 45 metres long. A light stands at each end and every 3 metres along the path. How many lights are there?
270|A robot faces north and turns clockwise until it first faces west. How many degrees does it turn?
1250|I poured 750 millilitres from a full 2 litre jug. How many millilitres remain?
350|A parcel weighs 2 kg including its box. The contents weigh 1650 grams. What does the empty box weigh in grams?
18|The mean of three test scores is 15. Two scores are 11 and 16. What is the third score?
13|Four hikers walked 8, 12, 14 and 18 km respectively. What is the median distance in km?
6|Our team scored 6, 8, 4, 6, 5 and 6 goals in six matches. What was the most frequent score?
19|Temperatures ranged from 7 degrees below zero to 12 degrees above zero. What was the difference in degrees?
10|Five friends each shake hands once with every other friend. How many handshakes take place?
12|A lunch menu offers 3 sandwiches, 2 drinks and 2 fruits. How many different lunches can I choose with one of each?
31|On Monday I saved 1 coin. Each day after that I saved twice as many as the day before. How many coins did I save from Monday through Friday?
36|In a theatre the first row has 12 seats. Each following row has 3 more seats than the previous one. How many seats are in row 9?
70|A cyclist rides at a steady 20 kilometres per hour for 3 hours and 30 minutes. How many kilometres does she cover?
16|A map uses 1 cm for every 4 km. Two towns are 64 km apart. How far apart are they on the map in cm?
8|A tank contains 60 litres. Each minute 9 litres flow in and 4 drain out. How many minutes until the tank holds 100 litres?
42|A snail climbs 8 cm each day and slips 2 cm each night. After 7 full days and nights, how many cm above its starting point is it?
20|A father is three times as old as his son. Their ages add up to 80 years. How old is the son in years?
26|I think of a number, halve it and add 9. The result is 22. What was my number?
72|A hall has 9 round tables with 8 places each. The 3 musicians stand on stage. How many guests can sit at the tables?
12|There are 11 bicycles and tricycles in a yard with 26 wheels in total. How many wheels belong to the tricycles?"""

_CODING = """I want a Python loop that yields both the line number and the text, starting at line one. Show a short example.
Why does comparing a JavaScript array with [] fail even when the array is empty?
Write a SQL query to list customers who have never placed an order. Use customers.id and orders.customer_id.
How can I make a long web address wrap inside a narrow card using CSS?
Suggest a short commit message for a fix that keeps the search box focused after clearing it.
Show a Rust match expression that turns an optional name into a greeting.
In a shell script, how do I print a file name containing spaces without splitting it?
I keep getting KeyError on optional fields in a Python dictionary. Show a sensible default for city.
Explain why my HTML label does not focus its input when I click it.
Write a regular expression for a product code made of three uppercase letters and four digits.
Give me a tiny JSON example for a playlist containing two tracks and their durations.
How do I undo the staging of one Git file while preserving the changes in my editor?
What does await do in a JavaScript function? Use a weather app as an example.
I need a Python function to return the first nonblank line in a text string.
Show a single SQL update that marks overdue library loans as late using due_date and returned_at.
My C loop starts at zero and accesses arr[10] in a ten element array. Where should it stop?
Suggest three useful boundary tests for a username limited to 24 characters.
In a Markdown table, how do I display a vertical bar inside a cell?
Write a small Go function that returns the larger of two integers without importing anything.
What is a database transaction? Explain with an example involving a reserved theatre seat.
Show a TypeScript interface for a book with an optional publication year.
How can I make a button respond to Enter without writing a custom keyboard event handler?
A Python script must read a file beside the script even when launched elsewhere. Show the path expression.
What is the difference between a stack and a queue in a print shop?
Give me an example of a meaningful error message when a spreadsheet import lacks a price column.
How can I select all rows from a pandas table where the city starts with B?
My web page shifts when images load. Which two attributes should I add to each image tag?
Write a Java method that checks whether a string is null or blank.
What would you name a boolean that says whether the current draft has unsaved edits?
Show how to sort a list of Python tuples by descending second element.
Sketch a simple folder structure for a small static site with photos and one stylesheet.
Why does printing a floating point sum sometimes show a long trail of digits? Explain to a beginner."""

_CHAT = """Help me politely ask a neighbour to bring in a parcel while I am away.
Suggest two indoor games for a rainy afternoon with a deck of cards.
Write a brief notice that the museum lift will be closed on Tuesday morning.
What is a simple way to explain shadows to a curious six year old?
Give me a friendly first line for a postcard from a windy seaside village.
I have lentils, onions and carrots. Suggest a quick dinner and one seasoning.
How could I remember which suitcase is mine at baggage claim without buying anything?
Turn this into a kinder request for a teammate. You keep leaving the meeting room untidy.
Write two questions I could ask my grandfather about his first job.
Suggest a name and a short slogan for a mobile bicycle repair stall.
My book club keeps running out of time. Propose a simple structure for a half hour discussion.
Describe a quiet train platform at sunrise in one vivid sentence.
What can I do with a collection of mismatched buttons besides sewing them on clothes?
Give me a memorable way to distinguish stalactites from stalagmites.
Draft a quick message thanking a classmate for sharing their lecture notes.
What are two things to check before borrowing a tent for the weekend?
Suggest a low cost way to make a small balcony feel welcoming.
Write a cheerful announcement for a school garden seed swap on Friday.
Explain the difference between a biography and a memoir using plain English.
What should I put on a handwritten label for a box of old family photographs?
Help me decline a second helping at dinner while complimenting the cook.
Give me an opening question for a podcast interview with a local potter.
Invent a tiny mystery involving a missing umbrella and a dry doorstep.
How can I practise speaking more slowly before a short presentation?
I need a sensible packing list for sketching birds in a park for an hour.
Write a caption for a picture of a dog asleep on a pile of clean towels.
Offer a gentle way to ask a housemate to replace the milk they finish.
What makes a good landmark when giving walking directions to a visitor?
Suggest a simple ritual to mark finishing a difficult jigsaw puzzle with friends.
How would you explain an echo to someone standing in a tunnel?
Give me two ways to reuse a clean glass jam jar at a desk.
Write the last sentence of a story in which a lost letter finally reaches its reader."""


def cases():
    rows = []
    for i, line in enumerate(_MATH.splitlines(), 1):
        key, question = line.split("|")
        rows.append(dict(id=f"M-{i:02}", category="Math", prompt=question + _SUFFIX, expected=key))
    for label, prefix, text in (("Coding", "C", _CODING), ("Conversation", "D", _CHAT)):
        for i, prompt in enumerate(text.splitlines(), 1):
            rows.append(dict(id=f"{prefix}-{i:02}", category=label, prompt=prompt, expected=None))
    return rows
