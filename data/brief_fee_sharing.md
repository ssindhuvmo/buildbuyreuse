# Requirement brief

1. What do you need, in one sentence?
A rules engine that calculates how management fees and carried interest are shared between the manager, co-investors and placement agents, per fund.

2. Who will use it, and how many people?
Fund Accounting team of 12 run and review the calculations; 5 people in Finance view results.

3. Must-haves
Store each fund's fee-sharing rules, including side-letter exceptions, in one place; calculate quarterly splits per party automatically from those rules; use fund data from eFront, Yardi and Investran; full audit trail of who changed which rule, when, and which rule version produced each result; reviewer approval before results are used.

4. Nice-to-haves
"What if" view to test a new side-letter clause before it is signed.

5. When do you need it live?
Before the Q2 2027 close.

6. Rough budget per year
Not decided yet.

7. Systems it must connect to
eFront; Yardi; Investran; Snowflake for master data; Microsoft 365 sign-in.

8. Data and compliance
Confidential fund and investor fee data; must stay inside our Azure environment; results are audited.

9. How core is this to how you compete? (1-5)
4 - our fee terms are a key part of how we win mandates.

10. How often will the requirements change?
Often - every new side letter can add or change a rule.

11. Could your team build and run this?
Yes, the data engineering team has capacity from Q1 2027.

12. Anything already tried, ruled out or preferred?
Spreadsheets today, recalculated each quarter; slow and has caused errors. Not sure how many funds have fee-sharing terms, or whether placement agent fees follow the same rule types as co-investor splits.
