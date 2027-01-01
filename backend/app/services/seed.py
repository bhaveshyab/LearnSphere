"""Curated Discover courses. These are LearnSphere-authored public guides, not AI output."""
from sqlalchemy import select

from ..models import Chapter, Course, Lesson, PracticalAction
from .courses import SourceRef, _persist_lesson, build_local_lesson

CURATED = [
    {
        "title": "How Language Models Work",
        "category": "AI & Computer Science",
        "emoji": "🤖",
        "color": "#6F4E37",
        "difficulty": "beginner",
        "description": "Understand tokens, attention, training and hallucination — without the hype.",
        "objective": "Explain how a language model turns a prompt into a prediction, and why it can be confidently wrong.",
        "tags": ["AI", "LLMs", "NLP"],
        "chapters": [
            {
                "title": "From text to prediction",
                "summary": "Tokens, embeddings and next-token prediction.",
                "sections": [
                    {"heading": "Tokens and embeddings", "title": "Tokens: the pieces a model reads",
                     "text": ("A language model does not read words the way people do. It splits text into tokens, which are common words, word pieces, or single characters. The word 'learning' might become two tokens, while a rare name might become several. Each token is mapped to an integer ID from a fixed vocabulary. Before prediction, each token ID is turned into an embedding: a list of numbers that places the token in a high-dimensional space. During training, tokens that appear in similar contexts move closer together, so the embedding for 'king' ends up near 'queen' and 'doctor' near 'nurse'. Embeddings are learned, not written by hand. The same sentence can still produce different token counts in different models because each model has its own tokenizer. This matters when you estimate cost, context length, or why a model struggles to spell or count letters in a word.")},
                    {"heading": "Next-token prediction", "title": "How a model generates an answer",
                     "text": ("At its core, a language model predicts the next token given the tokens before it. It produces a score for every token in its vocabulary, turns those scores into probabilities, and samples one token. That token is appended to the input, and the process repeats. Generation is therefore a loop, not a single lookup. A temperature setting changes how sharply the model prefers its top choice: a low temperature makes output more predictable, while a high temperature makes it more varied and more likely to drift. Because the model chooses one token at a time, an early plausible but wrong choice can shape everything that follows. This is why a fluent answer can still contain a factual mistake. Fluency measures how typical the text looks, not whether it is true. Reliable systems add retrieval, tools and checking outside the model rather than trusting the model's confidence.")},
                ],
            },
            {
                "title": "Attention and limits",
                "summary": "Transformers, context windows, why models hallucinate and how to use them well.",
                "sections": [
                    {"heading": "Attention and context", "title": "Attention: letting tokens look at each other",
                     "text": ("The transformer is the architecture behind modern language models. Its central idea is attention. For each token, the model computes a query, a key and a value. The query is compared with the keys of other tokens to decide how much each one should influence the current token. For example, in the sentence 'The scientist gave the student her notes because she was leaving', attention helps connect 'she' to the right person. Multi-head attention runs several of these comparisons in parallel, so the model can track grammar, meaning and position at once. The context window is the maximum number of tokens the model can attend to in one call. Information outside that window is invisible. Even inside the window, models tend to use details near the start and end more reliably than details buried in the middle. Long prompts are therefore not automatically better prompts.")},
                    {"heading": "Hallucination and grounding", "title": "Why models hallucinate — and how to ground them",
                     "text": ("A language model is trained to produce likely text, not to verify facts. When it lacks a relevant memory, it may still generate a fluent answer that sounds authoritative. This failure is called hallucination. Hallucination is more likely for niche facts, precise numbers, citations and recent events. Retrieval-augmented generation, or RAG, reduces the problem by putting relevant source passages into the prompt and asking the model to answer from them. RAG is not a guarantee. The model can still misread a passage or ignore it. Strong systems require the model to cite source chunks, check that every citation refers to a real passage, and admit when the sources do not contain the answer. Grounding means the answer can be traced back to evidence. A useful habit is to ask: which exact sentence supports this claim, and where does that sentence come from?")},
                ],
            },
        ],
    },
    {
        "title": "Research Paper Bootcamp",
        "category": "Academic Skills",
        "emoji": "🔬",
        "color": "#78916C",
        "difficulty": "intermediate",
        "description": "Read papers in the right order, judge evidence, and take notes you can reuse.",
        "objective": "Read a research paper efficiently and judge whether its evidence supports its claims.",
        "tags": ["Research", "Reading", "Study skills"],
        "chapters": [
            {
                "title": "Read in layers",
                "summary": "A three-pass reading method and how to question a study's design.",
                "sections": [
                    {"heading": "Three-pass reading", "title": "The three-pass reading method",
                     "text": ("Most research papers should not be read from the first word to the last. Use three passes, each with a different purpose. In the first pass, read only the title, abstract, headings, figures and conclusion. Spend a few minutes and answer one question: what claim are the authors making? In the second pass, read the introduction and results carefully, but skip detailed proofs and implementation trivia. Look at each figure and ask what it shows and what it does not show. In the third pass, read the methods and limitations closely enough to judge whether the evidence supports the claim. Most papers never need a third pass. A literature review is not a reading contest. The goal is to decide which papers deserve deep attention and which only need a summary. Write one sentence after each pass so your future self knows why the paper mattered.")},
                    {"heading": "Baselines and validity", "title": "Baselines, controls and validity",
                     "text": ("A result means little without a fair comparison. A baseline is the method the new approach must beat. Ask whether the baseline is strong, current and tuned with the same care as the proposed method. Next look for controls: what was held constant so that the observed effect can be attributed to the intervention? A good experiment isolates one cause. In observational studies, the authors cannot randomly assign the treatment, so they adjust for confounders. Even then, hidden variables may remain. Validity has two faces. Internal validity asks whether the study measured what it claims within its own setup. External validity asks whether the finding generalises to other people, data or settings. A method tested on one small benchmark may not work in your project. Evidence is strongest when multiple independent teams, using different data, reach the same conclusion.")},
                ],
            },
            {
                "title": "Evidence and notes",
                "summary": "Reading numbers honestly and building a durable note system.",
                "sections": [
                    {"heading": "Reading statistics", "title": "Effect size, uncertainty and significance",
                     "text": ("Statistical significance is not the same as importance. A p-value tells you how surprising the data would be if there were no real effect. It does not tell you how large the effect is or whether it matters in practice. Always look for an effect size and an interval, such as a confidence interval. A narrow interval suggests a precise estimate; a wide interval means the study is compatible with many different truths. Beware of comparing many groups and reporting only the one that looked significant. This is called p-hacking, and it inflates false positives. Correlation is not causation: two variables can move together because a third factor drives both. When someone says a treatment 'works', ask three questions. How large was the effect? How uncertain is it? And in whom, or under what conditions, was it measured? Numbers should inform judgement, not replace it.")},
                    {"heading": "Literature notes", "title": "Turn reading into reusable notes",
                     "text": ("A paper you cannot find again is a paper you did not really read. Keep a literature note for every important source. Start with a full citation and a link. Then write the authors' main claim in one sentence, using your own words. Next record two or three pieces of evidence that support it, each with a page or section reference. Add a separate section for your reaction: doubts, connections to other papers and ideas for your own work. Distinguish clearly between what the authors wrote and what you think. A useful test is whether a colleague could understand your note without opening the paper. Finally, link the note to concepts and projects. Over time, these links become a map of your field. Notes are not an archive. They are a tool for thinking, so write them to be read again.")},
                ],
            },
        ],
    },
    {
        "title": "Personal Finance Foundations",
        "category": "Life & Money",
        "emoji": "🪙",
        "color": "#D49B53",
        "difficulty": "beginner",
        "description": "Build a budget, understand compound growth, and manage risk with calm, simple rules.",
        "objective": "Build a simple budget and explain how saving, compounding and diversification work together.",
        "tags": ["Finance", "Budgeting", "Investing"],
        "chapters": [
            {
                "title": "Cash flow and saving",
                "summary": "Budgets that survive real life and the emergency fund.",
                "sections": [
                    {"heading": "Budgeting", "title": "A budget is a plan for your next dollar",
                     "text": ("A budget is not a record of shame. It is a plan made before the money arrives. Start with your monthly take-home income, which is the amount that actually reaches your bank account after taxes and deductions. List fixed costs first, such as rent, utilities, insurance and minimum debt payments. Next estimate variable costs like food, transport and fun. A common starting point is the 50/30/20 rule: about half for needs, a third for wants, and a fifth for saving and debt repayment. Treat the percentages as a starting point, not a law. If housing takes half your income, adjust the other categories instead of giving up. Automate the saving part on payday, because money that is saved first is easier to protect from spending. Review the plan once a month for ten minutes. The best budget is the one you can keep during a normal, imperfect month.")},
                    {"heading": "Emergency funds", "title": "The emergency fund and high-interest debt",
                     "text": ("Before investing, build a cash buffer. An emergency fund is money set aside for unexpected necessary costs, such as a medical bill, a car repair or a sudden loss of income. Keep it in a separate, easily accessible savings account. Many people aim for three to six months of essential expenses. If that feels impossible, start with a smaller first target, such as one month, and build from there. High-interest debt is the other side of the same problem. When a credit card charges a very high annual rate, the guaranteed cost of that debt is usually larger than any realistic investment return. Paying it down is a reliable, tax-free return. Rank debts by interest rate first, while still making minimum payments on everything. Once the buffer exists and expensive debt is shrinking, you are ready to think about long-term investing.")},
                ],
            },
            {
                "title": "Growing and protecting money",
                "summary": "Compounding, risk, diversification and long-term habits.",
                "sections": [
                    {"heading": "Compounding", "title": "Compounding rewards time, not cleverness",
                     "text": ("Compound growth means your returns start earning returns too. If you invest 1,000 at an annual return of 8 percent, you gain 80 in the first year. In the second year you earn 8 percent on 1,080, which is about 86. The extra amount is small at first, so compounding feels invisible. Over decades it becomes the main force. The rule of 72 gives a quick estimate: divide 72 by the annual percentage return to see roughly how many years it takes money to double. At 8 percent that is about nine years. Two lessons follow. First, regular contributions matter more than perfect timing, because each contribution gets decades to grow. Second, fees matter: an annual fee of one percent may sound tiny, but it is charged on the whole balance every year and compounds against you. Low-cost, diversified funds are a common way to keep more of the return.")},
                    {"heading": "Risk and diversification", "title": "Risk, diversification and your time horizon",
                     "text": ("Risk in investing is not only the chance of losing money. It is also the chance that your money grows too slowly to meet your goal, and the chance that you panic and sell at the worst moment. Your time horizon is the expected number of years before you need the money. Money needed next year should not be in volatile assets. Money invested for decades can usually accept more short-term ups and downs in exchange for higher expected returns. Diversification spreads savings across many assets so that a single failure does not sink you. It cannot remove market-wide risk, but it reduces the risk tied to one company or one country. A simple principle is to match the risk you take to the time you have and the sleep you want. If a fall in prices would make you sell, your portfolio is too aggressive.")},
                ],
            },
        ],
    },
    {
        "title": "Data Literacy for Everyone",
        "category": "Data & Analysis",
        "emoji": "📊",
        "color": "#A58F7A",
        "difficulty": "beginner",
        "description": "Ask better questions about data, spot misleading charts, and avoid common reasoning traps.",
        "objective": "Interpret a chart or statistic critically and explain what it does and does not prove.",
        "tags": ["Data", "Statistics", "Critical thinking"],
        "chapters": [
            {
                "title": "Reading data honestly",
                "summary": "Where data comes from, what averages hide, and how baselines mislead.",
                "sections": [
                    {"heading": "Samples and averages", "title": "Samples, averages and missing context",
                     "text": ("A dataset is a set of decisions about what to count. Before trusting a number, ask who was measured, when, and how. A sample that only includes people who chose to respond is usually biased, because the people who answer surveys differ from those who ignore them. Even a large sample can be misleading if it is not representative. The mean is the sum divided by the count, and it is sensitive to unusually large or small values. The median is the middle value when the data is sorted, so a few billionaires barely move it. When income is described by the mean, most people may earn less than that number. Always ask which average is being used and why. A single summary number hides the spread. Two groups with the same average can have very different distributions, and decisions that work for the average person may fail for everyone else.")},
                    {"heading": "Baselines and rates", "title": "Baselines, rates and the right denominator",
                     "text": ("Many misleading claims come from a missing comparison. A company says sales rose by fifty percent, but what happened to the market or to last year? A treatment reduces risk by half, but half of what? If the risk falls from two in ten thousand to one in ten thousand, the relative change is large while the absolute change is tiny. Both are true, and both matter. Always look for the baseline and the denominator. Rates are usually more useful than raw counts for comparing groups of different sizes. If a city has more accidents than a village, that may simply reflect more cars. Per person, per mile, or per visit, the story can reverse. A good habit is to rewrite every percentage claim as a sentence: compared with what, over what period, out of how many? If the sentence cannot be completed, the claim is not ready to guide a decision.")},
                ],
            },
            {
                "title": "Charts and causal claims",
                "summary": "How charts persuade and when correlation is not causation.",
                "sections": [
                    {"heading": "Chart choices", "title": "How chart choices shape the message",
                     "text": ("A chart is an argument in visual form. The same data can look dramatic or boring depending on the choices behind it. A truncated vertical axis that starts at ninety rather than zero makes small changes look enormous. Dual axes can make two unrelated trends seem linked because the lines happen to cross. Area and volume tricks exaggerate differences, since the eye compares the whole shape, not just the height. When you meet a chart, read the title, axis labels and units before you look at the picture. Check whether the axis starts at zero and whether both axes use the same scale. Ask what is included and what is left out. Good charts make comparison easy and honest. If a chart needs a paragraph of excuses to be accurate, redraw it. The goal is not to make data look impressive. The goal is to help someone see what is actually there.")},
                    {"heading": "Causation", "title": "Correlation, causation and experiments",
                     "text": ("Two variables can be correlated without one causing the other. Ice cream sales and drowning deaths rise together, but ice cream does not cause drowning. Hot weather drives both. This is a confounding variable, a third factor that influences both measured variables. There are two other common explanations. Reverse causation means the effect actually causes the supposed cause. Coincidence means the pattern appeared by chance, especially when many possible correlations are tested. A randomised controlled trial is powerful because random assignment balances known and unknown confounders between groups. When randomisation is impossible, researchers use natural experiments, matching and statistical adjustment, but these rely on assumptions that can fail. To judge a causal claim, ask how the comparison was formed, whether confounders were handled, and whether the result replicated. A compelling story is not evidence of cause.")},
                ],
            },
        ],
    },
]


def seed_curated(db) -> int:
    existing = db.scalars(select(Course).where(Course.is_curated == True)).all()  # noqa: E712
    if existing:
        return 0
    created = 0
    lesson_seed = 31
    for spec in CURATED:
        course = Course(
            user_id=None, document_id=None, document_ids=[], title=spec["title"], description=spec["description"],
            overview=f"{spec['description']} This LearnSphere-curated guide gives you a clear path through the topic with practical checks for understanding.",
            objective=spec["objective"], difficulty=spec["difficulty"], language="en", lesson_duration=8,
            chapter_count=len(spec["chapters"]), learning_format="interactive", explanation_depth="balanced",
            status="published", progress=100, mode="curated",
            generation_note="Curated by LearnSphere editors. Built from LearnSphere's public starter guides, not AI-generated.",
            is_public=True, is_curated=True, cover_color=spec["color"], emoji=spec["emoji"], category=spec["category"],
            tags=spec["tags"], objectives=[f"Explain {t} clearly." for t in spec["tags"][:2]] + [spec["objective"]],
            estimated_minutes=len(spec["chapters"]) * 2 * 8,
        )
        db.add(course)
        db.flush()
        pos = 0
        for ci, ch in enumerate(spec["chapters"]):
            chapter = Chapter(course_id=course.id, title=ch["title"], summary=ch["summary"], position=ci)
            db.add(chapter)
            db.flush()
            for sec in ch["sections"]:
                ref = SourceRef(id=None, document_id=None, label=f"Curated guide · {sec['heading']}",
                                content=sec["text"], locator={"section": sec["heading"]})
                content = build_local_lesson(sec["title"], [ref], objective=spec["objective"], seed=lesson_seed, index=pos)
                lesson_seed += 1
                _persist_lesson(db, course, chapter, None, sec["title"], f"From the curated guide section “{sec['heading']}”.",
                                content, pos, None, "curated", "en",
                                "Curated LearnSphere guide. Built from LearnSphere's public starter text, not AI-generated.", 8)
                pos += 1
        db.commit()
        created += 1
    return created
