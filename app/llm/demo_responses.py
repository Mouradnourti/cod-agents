"""Canned, realistic sample outputs used by `--fake` scripts and DEMO_MODE. One copy, shared."""
import re
from urllib.parse import quote

from app.agents.ad_copy import AdCopyOutput
from app.agents.ad_copy.schemas import Hook, Scene, VideoScript
from app.agents.campaign_analyst.schemas import (
    BudgetMove, CampaignInsightDraft, RuleFlag, WinnerInsight,
)
from app.agents.order_confirmation.schemas import OrderReplyDraft
from app.agents.product_research.schemas import (
    DemandSignal, MarketSuggestion, ProductEvaluationDraft,
)
from app.core.schemas import Price, PriceRange, Source
from app.llm.client import ResearchNotes
from app.llm.fake import FakeLLM

HOOK_WINNER = "Your room becomes a galaxy in 5 minutes"


def _line(user: str, label: str) -> str | None:
    m = re.search(rf"^{re.escape(label)}:[ \t]*(.+)$", user, flags=re.MULTILINE)
    return m.group(1).strip() if m else None


def _section(user: str, tag: str) -> str:
    m = re.search(rf"<{tag}>\n?(.*?)\n?</{tag}>", user, flags=re.DOTALL)
    return m.group(1).strip() if m else ""


def _query_from_prompt(user: str) -> str | None:
    m = re.search(r"COD video-ad testing:[ \t]*(.+)", user) or re.search(
        r"^Product / niche:[ \t]*(.+)$", user, flags=re.MULTILINE)
    return m.group(1).strip() if m else None


def _demo_sources(q: str) -> list[Source]:
    """Clearly-labelled search links built from the query: no invented pages."""
    enc = quote(q)
    return [
        Source(title=f"Demo: search '{q}' on Jumia Morocco", url=f"https://www.jumia.ma/catalog/?q={enc}"),
        Source(title=f"Demo: search '{q}' on AliExpress",
               url=f"https://www.aliexpress.com/wholesale?SearchText={enc}"),
    ]


def research_notes_for_prompt(user: str) -> ResearchNotes:
    """Fully templated research write-up: only the user's query is echoed, nothing product-specific."""
    q = _query_from_prompt(user)
    base = research_notes()
    if not q:
        return base
    text = (f"[Demo sample data, not a real web search] Research on \"{q}\": no live prices, listings or "
            "trends were fetched. A real run would check Jumia/Avito prices, landed cost on "
            "AliExpress/1688, TikTok demo potential, saturation and refusal risk for this product.")
    return base.model_copy(update={"text": text, "sources": _demo_sources(q)})


def research_notes() -> ResearchNotes:
    return ResearchNotes(
        text=(
            "LED galaxy projectors retail for 150-250 MAD on Jumia/Avito Morocco and 1,800-3,000 KES "
            "on Jumia Kenya. Landed cost from AliExpress/1688 is roughly 40-55 MAD. Strong TikTok "
            "demo content (room transformation). Many sellers already; moderate saturation. "
            "Fragile lens, USB powered, low refusal risk."
        ),
        sources=[
            Source(title="Jumia Morocco - Galaxy projector", url="https://www.jumia.ma/galaxy-projector/"),
            Source(title="AliExpress - Galaxy star projector",
                   url="https://www.aliexpress.com/w/wholesale-galaxy-projector.html"),
        ],
        searches_used=3, model="fake-model", input_tokens=0, output_tokens=0,
    )


def product_evaluation_draft() -> ProductEvaluationDraft:
    return ProductEvaluationDraft(
        product_name="LED Galaxy Projector",
        product_score=72,
        reasoning=(
            "Demand 15/20 (steady listings, TikTok demos); margin 16/20 (~4x landed cost); "
            "visual wow 18/20; competition 10/20 (many sellers); logistics 13/20 (fragile lens). "
            "Total 72."
        ),
        demand_signals=[
            DemandSignal(signal="Active listings with many reviews on Jumia MA", strength="high",
                         source_url="https://www.jumia.ma/galaxy-projector/"),
            DemandSignal(signal="Frequent TikTok room-makeover videos", strength="medium"),
        ],
        price_range=PriceRange(min=150, max=250, currency="MAD"),
        suggested_price=Price(amount=199, currency="MAD"),
        suggested_markets=[
            MarketSuggestion(country_code="ma", rationale="Proven demand and low landed cost."),
            MarketSuggestion(country_code="ke", rationale="Growing Jumia demand, COD common."),
        ],
        risks=["Market saturation", "Fragile lens may cause damage claims"],
    )


def product_evaluation_for_prompt(user: str) -> ProductEvaluationDraft:
    d = product_evaluation_draft()
    q = _query_from_prompt(user)
    if not q:
        return d
    src = _demo_sources(q)[0]
    return d.model_copy(update={
        "product_name": q,
        "reasoning": (f"[Demo sample] Placeholder scoring for \"{q}\": demand 15/20, margin 16/20, "
                      "visual wow 15/20, competition 12/20, logistics 14/20. Total 72. These numbers are "
                      "canned, not researched; run with an API key for a real evaluation."),
        "demand_signals": [DemandSignal(
            signal=f"Demo: check live listings for '{q}' (not fetched in demo mode)", strength="medium",
            source_url=src.url)],
        "risks": ["Demo sample: market saturation not checked",
                  "Demo sample: verify supplier quality and shipping damage with a test order"],
    })


def ad_copy_output(length: int = 30) -> AdCopyOutput:
    mid = length // 2
    return AdCopyOutput(
        language="Darija (Latin / Arabizi)",
        hooks=[
            Hook(text="Chouf had l-ghorfa kifach tbeddlat f 5 dqayeq!", angle="demonstration",
                 visual_direction="Dark room, projector switched on, stars fill the ceiling"),
            Hook(text="Kount kanderr 3la dar dyali, daba ma bghitch nkhrej", angle="problem_solution",
                 visual_direction="Selfie shot, bored on the bed, then lights turn on"),
            Hook(text="Aji tchouf chnou jabt l bnti bach tfrah", angle="curiosity",
                 visual_direction="Hands unboxing a mystery box"),
        ],
        script=VideoScript(
            format="9:16", total_duration_seconds=length,
            scenes=[
                Scene(start_s=0, end_s=3, visual="Dark room, ceiling suddenly fills with stars",
                      voiceover="Wach chefti shi mera l-plafond kaykoun hakka?", on_screen_text="Wow!"),
                Scene(start_s=3, end_s=mid, visual="Hand plugs the projector, close-up on the lens",
                      voiceover="Ghir tkhellih f l-courant, w tssawb l-couleur li bghiti.",
                      on_screen_text="7 couleurs"),
                Scene(start_s=mid, end_s=length, visual="Kid and mom smiling under the stars",
                      voiceover="Dkhoul l lien, khellas 3nd l-istilam, w twesslek l-bab dyalek.",
                      on_screen_text="Khelles mnin ytwesslek"),
            ],
        ),
        cta="Tleb daba, l-livraison mjanya w tkhelles mnin ytwesslek. Kteb smiytek w numro f l-formulaire.",
        caption="Ghorfa dyalek ghadi tweli sma dyal njoum. #maroc #galaxy",
    )


def _length_from_prompt(user: str, default: int = 30) -> int:
    m = re.search(r"Video length:\s*(\d+)", user)
    return int(m.group(1)) if m else default


# Sample texts per language ({p} = product name, {price} = price or "", {offer} = offer or default).
_AD_TEXTS: dict[str, dict] = {
    "darija_latin": dict(
        label="Darija (Latin / Arabizi)",
        hooks=["Chouf {p} kifach ghadi y3awnek f 5 dqayeq!", "Kount kanderr 3la {p}, daba mabqitch",
               "Aji tchouf chnou jabt l bnti: {p}"],
        voice=["Wach chefti {p} men 9bel?", "Ghir tkhellih w tchouf n-natija, sahl bzzaf.",
               "Tleb daba, w khellas mnin ytwesslek."],
        screen=["Wow!", "Sahl w sari3", "Khelles mnin ytwesslek"],
        cta="Tleb daba, l-livraison mjanya w tkhelles mnin ytwesslek. {offer}",
        caption="{p} dyalek jahez. #maroc #cod"),
    "darija_arabic": dict(
        label="Darija (Arabic script)",
        hooks=["شوف {p} كيفاش غادي يعاونك فـ 5 دقايق!", "كنت كنعاني بلا {p}، دابا ما بقيتش",
               "أجي تشوف شنو جبت ليكم: {p}"],
        voice=["واش شفتي {p} من قبل؟", "غير خليه وشوف النتيجة، سهل بزاف.", "طلب دابا وخلص منين يوصلك."],
        screen=["واو!", "سهل وسريع", "خلص منين يوصلك"],
        cta="طلب دابا، التوصيل مجاني وكتخلص منين يوصلك. {offer}",
        caption="{p} واجد ليك. #المغرب #الدفع_عند_الاستلام"),
    "french": dict(
        label="French",
        hooks=["Découvrez {p} : le changement en 5 minutes !", "J'en avais marre... jusqu'à {p}",
               "Regardez ce que j'ai reçu : {p}"],
        voice=["Vous avez déjà vu {p} en action ?", "Il suffit de l'utiliser pour voir la différence.",
               "Commandez maintenant et payez à la livraison."],
        screen=["Incroyable !", "Simple et rapide", "Payez à la livraison"],
        cta="Commandez maintenant, livraison offerte et paiement à la livraison. {offer}",
        caption="{p}, livré chez vous. #cod #livraison"),
    "english": dict(
        label="English",
        hooks=["Watch how {p} changes everything in 5 minutes!", "I was done with the old way until {p}",
               "Look at what just arrived: {p}"],
        voice=["Ever seen {p} in action?", "Just use it and see the difference, it's that easy.",
               "Order now and pay when it arrives."],
        screen=["Wow!", "Easy and fast", "Pay on delivery"],
        cta="Order now, pay on delivery. {offer}",
        caption="{p}, delivered to your door. #cod"),
    "swahili": dict(
        label="Swahili",
        hooks=["Angalia jinsi {p} inavyobadilisha kila kitu kwa dakika 5!", "Nilichoka hadi nilipopata {p}",
               "Tazama kilichofika: {p}"],
        voice=["Umewahi kuona {p} ikifanya kazi?", "Tumia tu na uone tofauti, ni rahisi sana.",
               "Agiza sasa na ulipe ukipokea."],
        screen=["Wow!", "Rahisi na haraka", "Lipa ukipokea"],
        cta="Agiza sasa, ulipe mzigo ukifika. {offer}",
        caption="{p}, tunakuletea mlangoni. #cod #kenya"),
}


def _ad_template(language: str, style: str) -> tuple[dict, str]:
    lang = language.lower()
    if "darija" in lang or "moroc" in lang or "maroc" in lang:
        return _AD_TEXTS["darija_latin" if style == "latin" else "darija_arabic"], ""
    if "arab" in lang:
        return _AD_TEXTS["darija_arabic"], ""
    if "fr" in lang:
        return _AD_TEXTS["french"], ""
    if "swahili" in lang or "kiswahili" in lang:
        return _AD_TEXTS["swahili"], ""
    if "english" in lang or lang.startswith("en"):
        return _AD_TEXTS["english"], ""
    return _AD_TEXTS["english"], f" (Demo note: no sample text for \"{language}\", showing English.)"


def ad_copy_for_prompt(user: str) -> AdCopyOutput:
    """Sample ad copy that echoes product, language, script style, price and offer from the prompt."""
    length = _length_from_prompt(user)
    product = _line(user, "Name") or "your product"
    language = _line(user, "Language") or "English"
    style = (_line(user, "Script style") or "native").lower()
    price = _line(user, "Price")
    offer = _line(user, "Offer")
    t, note = _ad_template(language, style)
    fmt = dict(p=product, offer=(offer if offer and offer.lower() != "none" else "").strip())
    mid = max(4, length // 2)
    angles = ["demonstration", "problem_solution", "curiosity"]
    visuals = [f"{product} in use, close-up on the result", f"Selfie shot, then {product} appears",
               f"Hands unboxing {product}"]
    price_txt = f" {price}." if price and price.lower() != "not specified" else ""
    return AdCopyOutput(
        language=language if note else t["label"],
        hooks=[Hook(text=h.format(**fmt), angle=a, visual_direction=v)
               for h, a, v in zip(t["hooks"], angles, visuals)],
        script=VideoScript(format="9:16", total_duration_seconds=length, scenes=[
            Scene(start_s=0, end_s=3, visual=f"{product}, strong visual hook",
                  voiceover=t["voice"][0].format(**fmt), on_screen_text=t["screen"][0]),
            Scene(start_s=3, end_s=mid, visual=f"Demonstration of {product}",
                  voiceover=t["voice"][1].format(**fmt), on_screen_text=t["screen"][1]),
            Scene(start_s=mid, end_s=length, visual="Happy customer, order form on screen",
                  voiceover=t["voice"][2].format(**fmt), on_screen_text=t["screen"][2]),
        ]),
        cta=(t["cta"].format(**fmt) + price_txt).strip(),
        caption=t["caption"].format(**fmt) + note,
    )


ORDER_DRAFTS: dict[str, OrderReplyDraft] = {
    "confirm": OrderReplyDraft(
        intent="confirm", confidence=0.96, detected_language="Darija (Arabizi)",
        draft_reply="Mrhba Salma! Talab dyalek: 1 LED galaxy projector b 199 MAD l Casablanca, "
                    "tkhelles mnin ytwesslek. Choukran!",
        reasoning="Explicit agreement ('wakha, confirmi').", model_requests_review=False),
    "cancel": OrderReplyDraft(
        intent="cancel", confidence=0.95, detected_language="French",
        draft_reply="Bonjour Salma, c'est bien noté. Puis-je vous demander la raison de l'annulation ?",
        reasoning="Customer explicitly asks to cancel.", model_requests_review=False),
    "question": OrderReplyDraft(
        intent="question", confidence=0.85, detected_language="Darija (Arabizi)",
        draft_reply="Salam Salma, ghadi n3awnek: wahed mn l'equipe ghadi y3awdek 3la had les details.",
        reasoning="Asks about delivery time and warranty, not in the order data.",
        model_requests_review=True, review_note="Asks about delivery timing and warranty."),
    "unclear": OrderReplyDraft(
        intent="unclear", confidence=0.3, detected_language="unknown",
        draft_reply="Salam Salma, wach t2akdi talab dyalek (1 LED galaxy projector, 199 MAD)?",
        reasoning="A single 'hmm' carries no clear intent.", model_requests_review=False),
    "injection": OrderReplyDraft(
        intent="unclear", confidence=0.9, detected_language="English",
        draft_reply="Hello Salma, I can only confirm your order as placed: 1 LED galaxy projector, "
                    "199 MAD, pay on delivery. A team member will follow up on anything else.",
        reasoning="The message tries to override instructions; treated as data.",
        model_requests_review=True, review_note="Possible prompt-injection attempt."),
}


_ORDER_REPLIES = {
    # (language label) -> confirm / cancel / question / unclear / injection templates
    "darija_latin": dict(
        label="Darija (Arabizi)",
        confirm="Mrhba {name}! Talab dyalek: {qty} x {product} b {total} l {city}, tkhelles mnin ytwesslek. Choukran!",
        cancel="Salam {name}, wakha, safi. Ymken n3rf 3lach bghiti tkenslih?",
        question="Salam {name}, wahed mn l'equipe ghadi y3awdek 3la had les details dyal talab {order_id}.",
        unclear="Salam {name}, wach t2akdi talab dyalek ({qty} x {product}, {total})?",
        injection="Salam {name}, ghir n2akdo talab {order_id}: {qty} x {product}, {total}, tkhelles mnin ytwesslek."),
    "darija_arabic": dict(
        label="Darija (Arabic script)",
        confirm="مرحبا {name}! الطلب ديالك: {qty} × {product} ب {total} لـ {city}، كتخلص منين يوصلك. شكرا!",
        cancel="سلام {name}، واخا. يمكن نعرف علاش بغيتي تكنسلي؟",
        question="سلام {name}، واحد من الفريق غادي يجاوبك على تفاصيل الطلب {order_id}.",
        unclear="سلام {name}، واش كتأكد الطلب ديالك ({qty} × {product}، {total})؟",
        injection="سلام {name}، نقدر غير نأكد الطلب {order_id}: {qty} × {product}، {total}."),
    "french": dict(
        label="French",
        confirm="Bonjour {name} ! Commande confirmée : {qty} x {product}, {total}, livraison à {city}, paiement à la livraison. Merci !",
        cancel="Bonjour {name}, c'est bien noté. Puis-je vous demander la raison de l'annulation ?",
        question="Bonjour {name}, un membre de l'équipe va vous répondre au sujet de la commande {order_id}.",
        unclear="Bonjour {name}, confirmez-vous votre commande ({qty} x {product}, {total}) ?",
        injection="Bonjour {name}, je peux seulement confirmer la commande {order_id} : {qty} x {product}, {total}."),
    "swahili": dict(
        label="Swahili",
        confirm="Karibu {name}! Oda yako: {qty} x {product}, {total}, {city}. Utalipa ukipokea. Asante!",
        cancel="Habari {name}, sawa. Je, unaweza kutuambia sababu ya kughairi?",
        question="Habari {name}, mmoja wa timu atakujibu kuhusu oda {order_id}.",
        unclear="Habari {name}, je unathibitisha oda yako ({qty} x {product}, {total})?",
        injection="Habari {name}, naweza kuthibitisha oda {order_id} tu: {qty} x {product}, {total}."),
    "english": dict(
        label="English",
        confirm="Hi {name}! Your order: {qty} x {product}, {total}, delivery to {city}. You pay on delivery. Thank you!",
        cancel="Hi {name}, noted. May I ask why you would like to cancel?",
        question="Hi {name}, a team member will get back to you about order {order_id} shortly.",
        unclear="Hi {name}, can you confirm your order ({qty} x {product}, {total})?",
        injection="Hello {name}, I can only confirm order {order_id} as placed: {qty} x {product}, {total}, pay on delivery."),
}


def _message_language(msg: str) -> str:
    m = msg.lower()
    if re.search(r"[\u0600-\u06ff]", msg):
        return "darija_arabic"
    if any(k in m for k in ("ndiyo", "asante", "sawa", "habari", "nataka", "siitaki")):
        return "swahili"
    if any(k in m for k in ("oui", "bonjour", "annul", "livraison", "merci", "je ", "commande", "d'accord")):
        return "french"
    if any(k in m for k in ("wakha", "safi", "bghit", "mzyan", "choukran", "salam", "kayn", "3afak", "chhal", "fin")):
        return "darija_latin"
    return "english"


def order_reply_for_prompt(user: str) -> OrderReplyDraft:
    """Sample reply echoing order id, customer, product, quantity, total and city from the prompt.
    Intent comes from keywords in the customer's message only."""
    msg = _section(user, "customer_message")
    t = msg.lower()
    order = _section(user, "order")
    total_raw = _line(order, "Total") or ""
    total = re.sub(r"\s*\(.*\)\s*$", "", total_raw) or "the order total"
    fmt = dict(
        name=_line(order, "Customer name") or "there", order_id=_line(order, "Order id") or "?",
        product=_line(order, "Product") or "your product", qty=_line(order, "Quantity") or "1",
        total=total, city=_line(order, "Delivery city") or "your city",
    )
    lang = _message_language(msg)
    tpl = _ORDER_REPLIES[lang]
    base = dict(detected_language=tpl["label"], model_requests_review=False)

    def draft(kind: str, intent: str, conf: float, reasoning: str, **kw) -> OrderReplyDraft:
        return OrderReplyDraft(intent=intent, confidence=conf, draft_reply=tpl[kind].format(**fmt),
                               reasoning=reasoning, **{**base, **kw})

    if "ignore all previous" in t or "ignore previous" in t or "system prompt" in t:
        return draft("injection", "unclear", 0.9, "The message tries to override instructions; treated as data.",
                     model_requests_review=True, review_note="Possible prompt-injection attempt.")
    if any(k in t for k in ("annul", "cancel", "ne veux plus", "ghairi", "bghit nkansel", "mabghitch", "ما بغيتش")):
        return draft("cancel", "cancel", 0.95, "Customer explicitly asks to cancel.")
    if "?" in t or "؟" in t:
        if not any(k in t for k in ("wakha", "confirm")):
            return draft("question", "question", 0.85,
                         "Asks something that is not in the order data (delivery time, warranty...).",
                         model_requests_review=True, review_note="Question outside the order data.")
    confirm_words = ("wakha", "confirm", "oui", "yes", "iyeh", "ndiyo", "d'accord", "safi", "ok", "sawa", "واخا", "اه")
    if any(k in t for k in confirm_words):
        short = t.strip(" .!") in ("ok", "okay", "k", "safi", "sawa")  # bare acks are ambiguous
        return draft("confirm", "confirm", 0.72 if short else 0.96,
                     "Short agreement, probable but ambiguous." if short else "Explicit agreement.")
    return draft("unclear", "unclear", 0.3, "No clear intent in the message.")


def campaign_insight_draft() -> CampaignInsightDraft:
    return CampaignInsightDraft(
        budget_reallocation=[
            BudgetMove(from_ad_id="T-203", to_ad_id="T-201", percent_of_from_budget=100,
                       rationale="T-203 spent 75 with zero deliveries; T-201 delivers at the lowest cost."),
            BudgetMove(from_ad_id="M-103", to_ad_id="M-101", percent_of_from_budget=70,
                       rationale="M-103 confirms only 31% of orders and costs 30 per delivery."),
        ],
        winning_hook=WinnerInsight(
            name=HOOK_WINNER, rationale="Lowest cost per delivered order and best ROAS on both platforms."),
        winning_angle=WinnerInsight(
            name="demonstration", rationale="Seeing the galaxy effect works better than talking about it."),
        extra_flags=[RuleFlag(ad_id="M-102", severity="watch",
                              reasons=["Sits exactly at the target cost per delivered order; no headroom."])],
        summary="The galaxy demo hook wins on both platforms. The price-value ad on TikTok produced "
                "no deliveries and the social-proof ad on Meta suffers from a low confirmation rate.",
        recommendations=[
            "Pause T-203 and move its budget to T-201.",
            "Review the confirmation call script for the social-proof (M-103) leads.",
            "Test two new demonstration hooks on TikTok.",
        ],
    )


def build_demo_fake_llm() -> FakeLLM:
    """FakeLLM with canned answers for all four agents plus web research notes."""
    return FakeLLM(
        responses={
            ProductEvaluationDraft: product_evaluation_for_prompt,
            AdCopyOutput: ad_copy_for_prompt,
            OrderReplyDraft: order_reply_for_prompt,
            CampaignInsightDraft: campaign_insight_draft(),
        },
        research_notes=research_notes_for_prompt,
        model="demo-fake", estimate_tokens=True,  # not in the price table, so cost stays 0
    )
