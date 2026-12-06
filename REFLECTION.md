# Reflection: Individual AI Project (20595 Business Analytics)

## What I did and why

I started from a user and a question, as the professor advised at his office hours, not from the data. The user is a government policymaker with a limited well-being budget. The question: where does a country's happiness gap to the 20 happiest countries come from (income, social support, health, freedom, trust, generosity, or an unexplained remainder), and does it differ between lower- and higher-income countries? My theory was that in poorer countries the gap is mostly material and in richer ones mostly institutional. Before any analysis I wrote in `plan.md` what result would prove me wrong. I chose the World Happiness Report because it splits each country's score into the components the question needs, using public copies of its yearly tables.

I worked with OpenCode in stages, one session each: rules and plan, a first data report, loading and validation, the analysis, a review by a new OpenCode session that started with no memory of the earlier ones and audited their work line by line, fixes, and a rewrite so that one command runs on another dataset. I approved every action and logged each error in `mistakes.md`. The professor also asked for a product that is general, so I built the agent for the policymaker: someone who can run one command on a similar dataset and get the same kind of analysis I produced on mine. To make that trustworthy I put the critique into the code too, as a critic that recomputes the key numbers and refuses to write a report if they disagree. I then tested the whole pipeline on a second dataset, a World Happiness Report 2020-2021 file.

## What went wrong and why

The analysis numbers held up. What failed were mostly the agent's claims about its own work. It said the code was driven by the config file, but the fresh-session review, and later a test that changed the config, showed that parts ignored it: it had followed "make it generic" only where I named the places. Earlier, a bootstrap run produced an impossible confidence interval, and the agent several times started the next step without reporting the last, and once tried a command I could not read. After one code change, the result tables were unchanged, but a table in the written report came out broken. My checks only covered the numbers, so I found it by comparing the new report with the old one. On the second dataset the critic rejected numbers typed into the report text in the config, and a placebo check failed because its tolerance had been set on the larger first dataset. I did not loosen it to get a pass: I reported 2020-2021 as not validated at the planned tolerance, and a later run with a looser tolerance is labelled as chosen after the fact.

I was not a perfect checker either, nor was the second assistant, a separate Claude chat that reviewed the agent's reports. It gave me data facts that the agent's own checks disproved, and I approved one permission prompt without reading it. It still worked, because the errors rarely overlapped: I read every prompt and output file, the assistant read the agent's reports against my instructions, and the agent's read-only checks settled disagreements. The free models also hit their daily limit twice, so from the second stop I used a paid OpenCode Go endpoint, which the brief does not list; the data was public, with no private information, and I disclosed it. Long sessions also lost detail as the context window filled, so I used one session per stage with a written handoff.

## What I learned

A step the agent reports as done is a claim, not evidence. Galiani, López and Sosa (2026), from the brief's reading list, found that agents fix code that crashes, but only about half of the code that runs and gives a wrong answer, and my worst faults ran without errors. What worked was starting from the question, checking at the source, and testing the critic with deliberately broken inputs.

Some of this I did from the start and some only after being caught. Next time I would, from the first session, record the agent's unasked choices and the model per stage as I go (I assembled both at the end), set tolerances before any run, and write the "is it really generic" test first. I would rely on the agent for code I can check cheaply, never for its summary of what it did.

## Conclusion

The agent was a fast builder but a weak judge of its own work, so my checks mattered more than its summaries. The pipeline I hand in runs on two datasets and is verified at every stage, and I have stated where it is not validated.
