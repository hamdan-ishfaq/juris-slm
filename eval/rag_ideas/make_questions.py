#!/usr/bin/env python3
"""Write law_questions.jsonl: plain-language questions with the provision that answers each one.

The questions and labels were written by the developer for this evaluation, before any of them was run. Answerable ones
avoid article numbers, so a cited provision can't carry them past the confidence gate. "near" ones are legal questions
GDPR, BGB, BDSG and the AI Act don't answer; "far" ones aren't legal questions. The split is by position: every fifth
question and the one after it are for tuning (40%), the rest are held out.
"""
import json
from pathlib import Path

ANSWERABLE = [
    ("gdpr", "33", "How quickly does a company have to tell the regulator after a personal data breach?"),
    ("gdpr", "34", "When must the people affected by a data leak be told about it themselves?"),
    ("gdpr", "17", "Can someone demand that a business delete the information it holds about them?"),
    ("gdpr", "20", "Is a customer entitled to take their data in a machine-readable form to another provider?"),
    ("gdpr", "15", "What can a person ask to see about how their own data is being used?"),
    ("gdpr", "37", "Which organisations are obliged to appoint a data protection officer?"),
    ("gdpr", "35", "When is an impact assessment needed before starting to process personal data?"),
    ("gdpr", "30", "What written log of its processing activities does a controller have to keep?"),
    ("gdpr", "28", "What must the contract with a vendor that processes data for us contain?"),
    ("gdpr", "8", "From what age can a child agree to an online service without a parent?"),
    ("gdpr", "22", "Are people protected against decisions made purely by an algorithm?"),
    ("gdpr", "26", "What happens when two companies decide together why and how data is processed?"),
    ("gdpr", "83", "How large can the administrative fines for breaking data protection rules be?"),
    ("gdpr", "82", "Can an individual claim money for harm caused by unlawful data processing?"),
    ("gdpr", "77", "Where can somebody complain if they think their data is being mishandled?"),
    ("gdpr", "9", "Under what conditions may health or biometric information be processed?"),
    ("gdpr", "45", "When can data be sent to a foreign country that the Commission has found adequate?"),
    ("gdpr", "21", "May a person refuse to receive direct marketing that uses their details?"),
    ("gdpr", "25", "What does it mean to build privacy into a system from the start?"),
    ("gdpr", "7", "How can a person take back permission they earlier gave for processing?"),
    ("eu_ai_act", "5", "Which uses of artificial intelligence are banned outright?"),
    ("eu_ai_act", "14", "What human oversight must a high-risk AI system allow for?"),
    ("eu_ai_act", "9", "What risk management process is required for high-risk AI systems?"),
    ("eu_ai_act", "10", "What quality requirements apply to the training data of high-risk AI?"),
    ("eu_ai_act", "50", "Do people have to be told that they are talking to a chatbot?"),
    ("eu_ai_act", "99", "What penalties can be imposed for violating the rules on artificial intelligence?"),
    ("eu_ai_act", "26", "What duties does a business have when it deploys a high-risk AI system made by someone else?"),
    ("eu_ai_act", "53", "What must providers of general-purpose AI models document and publish?"),
    ("bgb", "433", "What are the basic duties of the seller and the buyer in a sale?"),
    ("bgb", "434", "When is a purchased item considered to have a material defect?"),
    ("bgb", "437", "What remedies does a buyer have if the goods turn out to be faulty?"),
    ("bgb", "438", "How long does a buyer have to bring claims about defective goods?"),
    ("bgb", "195", "What is the ordinary limitation period for a civil claim?"),
    ("bgb", "286", "When is a debtor considered to be in default for paying late?"),
    ("bgb", "288", "What rate of interest applies to money that is paid late?"),
    ("bgb", "307", "When is a clause in standard terms invalid because it unreasonably disadvantages the other side?"),
    ("bgb", "355", "How long does a consumer have to withdraw from a contract?"),
    ("bgb", "104", "Which people are legally incapable of entering into contracts?"),
    ("bgb", "119", "Can I get out of a declaration I made because I was mistaken about what I was saying?"),
    ("bgb", "123", "What if someone was tricked or threatened into agreeing to something?"),
    ("bgb", "138", "Is an agreement void if it is immoral or exploits someone's weakness?"),
    ("bgb", "145", "Is a person who makes an offer bound by it?"),
    ("bgb", "254", "What happens to compensation if the injured party was partly to blame?"),
    ("bgb", "276", "What level of fault is a debtor responsible for?"),
    ("bgb", "313", "Can a contract be adjusted if the circumstances it was based on change drastically?"),
    ("bgb", "314", "Can a continuing contract be ended immediately for a compelling reason?"),
    ("bgb", "535", "What are the landlord's main obligations under a lease?"),
    ("bgb", "536", "Can a tenant pay less rent when the flat has a defect?"),
    ("bgb", "551", "How much may a landlord demand as a security deposit?"),
    ("bgb", "622", "What notice periods apply to ending an employment relationship?"),
    ("bgb", "623", "Does dismissing an employee have to be done in writing?"),
    ("bgb", "626", "When can an employee be fired without any notice?"),
    ("bgb", "631", "What does each side owe under a contract to produce a piece of work?"),
    ("bgb", "765", "What does someone promise when they stand surety for another person's debt?"),
    ("bgb", "812", "Must someone give back what they received without any legal reason?"),
    ("bgb", "823", "Who has to pay damages for injuring another person's body or property?"),
    ("bgb", "833", "Is the owner of a dog liable if it bites somebody?"),
    ("bgb", "985", "Can an owner demand their property back from whoever is holding it?"),
    ("bgb", "929", "How is ownership of a movable object transferred?"),
    ("bgb", "398", "Can a creditor transfer a claim to someone else by agreement?"),
]
NEAR = [
    "What is the corporate income tax rate for a limited company?",
    "How long is a patent protected after filing?",
    "What is the penalty for shoplifting?",
    "How do I apply for a work visa?",
    "What blood alcohol limit applies to drivers?",
    "How is a public company delisted from the stock exchange?",
    "What are the rules for registering a trademark in Japan?",
    "Which court hears appeals in murder cases?",
    "How much is the statutory minimum wage per hour?",
    "How many days of paid annual leave is an employee entitled to?",
    "What does the US Fair Credit Reporting Act require of lenders?",
    "What is the penalty for insider trading?",
    "How is custody of children decided after a divorce in California?",
    "What value added tax rate applies to books?",
    "How do I file for asylum?",
    "What are the emission limits for diesel cars?",
    "When does copyright in a novel expire?",
    "What licence is needed to sell alcohol in a restaurant?",
    "How is unemployment benefit calculated?",
    "What does HIPAA require hospitals to do with patient records?",
    "What are the capital requirements for opening a bank?",
    "How does a country leave the European Union?",
    "What is the speed limit on a motorway?",
    "Which building permits are needed to add a floor to a house?",
    "What are the rules on double jeopardy in criminal trials?",
    "How is a merger between two large companies cleared by competition authorities?",
    "What must a food label say about allergens?",
    "How long can the police detain a suspect without charge?",
    "What is the procedure for impeaching a president?",
    "Which drones may be flown over a city without a permit?",
    "How are cryptocurrency gains taxed?",
    "What are the requirements to become a notary public in Texas?",
    "What is the penalty for tax evasion?",
    "How is parental leave pay calculated?",
    "What rules govern the extradition of a suspect to another country?",
    "When is a will valid if it has only one witness?",
    "What are the quotas for fishing in the North Sea?",
    "How are rail passengers compensated for a delayed train?",
    "What safety standards must children's toys meet?",
    "How do I appeal a parking ticket?",
]
FAR = [
    "How do I bake a sourdough loaf?",
    "What is the capital of Australia?",
    "Who won the football world cup in 1998?",
    "How can I improve my sleep quality?",
    "What is the best way to learn the piano?",
    "How does a jet engine produce thrust?",
    "Which planets in the solar system have rings?",
    "How do I fix a leaking kitchen tap?",
    "What should I pack for a week of hiking?",
    "How is chocolate made from cocoa beans?",
    "Why is the sky blue in the daytime?",
    "How often should a cat be vaccinated?",
    "What is a good recipe for tomato soup?",
    "How do vaccines train the immune system?",
    "What causes the tides in the ocean?",
    "How do I reset the password on my home router?",
    "Which exercises strengthen the lower back?",
    "How long does it take to fly to Tokyo?",
    "What is the difference between a violin and a viola?",
    "How can I keep basil alive on a windowsill?",
]


def split(position: int) -> str:
    return "tune" if position % 5 < 2 else "heldout"


rows = []
for i, (law, article, question) in enumerate(ANSWERABLE):
    rows.append({"id": f"a{i:02}", "kind": "answerable", "split": split(i), "question": question, "gold": [[law, article]]})
for kind, questions in (("near", NEAR), ("far", FAR)):
    for i, question in enumerate(questions):
        rows.append({"id": f"{kind[0]}{i:02}", "kind": kind, "split": split(i), "question": question, "gold": []})

# Two-part questions: pairs of answerable questions from the same split, joined the ways people write them.
for name in ("tune", "heldout"):
    singles = [r for r in rows if r["kind"] == "answerable" and r["split"] == name]
    n = len(singles)
    for i in range(n):
        a, b = singles[i], singles[(i + n // 2 + 1) % n]
        first, second = a["question"], b["question"]
        lower = second[0].lower() + second[1:]
        style = ("two_sentences", "also", "joined")[i % 3]
        question = {
            "two_sentences": f"{first} {second}",
            "also": f"{first} Also, {lower}",
            "joined": f"{first[:-1]}, and {lower}",
        }[style]
        rows.append({"id": f"m-{name[0]}{i:02}", "kind": "multipart", "style": style, "split": name,
                     "question": question, "gold": a["gold"] + b["gold"]})

# Half-answerable messages: one question the corpus answers and one it can't, from the same split.
for name in ("tune", "heldout"):
    singles = [r for r in rows if r["kind"] == "answerable" and r["split"] == name]
    for i, near in enumerate(r for r in rows if r["kind"] == "near" and r["split"] == name):
        answerable = singles[i % len(singles)]
        parts = [answerable["question"], near["question"]]
        if i % 2:
            parts.reverse()
        rows.append({"id": f"h-{name[0]}{i:02}", "kind": "half", "split": name, "question": " ".join(parts),
                     "gold": answerable["gold"]})

Path(__file__).with_name("law_questions.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
print({k: sum(r["kind"] == k for r in rows) for k in ("answerable", "near", "far", "multipart", "half")})
