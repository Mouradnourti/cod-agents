"""Customer-facing WhatsApp message templates (nothing is sent: the owner opens WhatsApp).

Five kinds x six languages of defaults live here; owners can override any of them (stored by
`TemplateStore`). Placeholders use {name}; unknown ones are rejected when a template is saved.
"""
import re
from typing import Any

from app.core.business import LANGUAGES
from app.core.config import get_settings

KINDS = ("confirmation", "followup", "shipped", "delivery_day", "review_request")
PLACEHOLDERS = ("first_name", "customer_name", "product", "quantity", "total", "currency", "city",
                "shop", "order_id", "courier", "tracking_number")

DEFAULTS: dict[str, dict[str, str]] = {
    "confirmation": {
        "darija_latin": (
            "Salam {first_name} 👋 Hna {shop}. Tlabti {quantity}× {product} b {total} {currency}, "
            "livraison l {city}. Wach nconfirmiw lik l commande? Jawbna b 'ah' wla 'la' 🙏"),
        "darija_arabic": (
            "السلام {first_name} 👋 معاك {shop}. طلبتي {quantity}× {product} بثمن {total} {currency}، "
            "التوصيل ل {city}. واش نأكدو ليك الطلب؟ جاوبنا ب 'اه' ولا 'لا' 🙏"),
        "french": (
            "Bonjour {first_name} 👋 Ici {shop}. Vous avez commandé {quantity}× {product} pour {total} "
            "{currency}, livraison à {city}. Confirmez-vous votre commande ? Répondez 'oui' ou 'non' 🙏"),
        "english": (
            "Hi {first_name} 👋 This is {shop}. You ordered {quantity}× {product} for {total} {currency}, "
            "delivery to {city}. Can we confirm your order? Reply 'yes' or 'no' 🙏"),
        "swahili": (
            "Habari {first_name} 👋 Hapa {shop}. Uliagiza {quantity}× {product} kwa {total} {currency}, "
            "uwasilishaji {city}. Tuthibitishe oda yako? Jibu 'ndiyo' au 'hapana' 🙏"),
        "arabic": (
            "مرحبا {first_name} 👋 معكم {shop}. لقد طلبتم {quantity}× {product} بسعر {total} {currency}، "
            "التوصيل إلى {city}. هل تؤكدون طلبكم؟ أجيبوا ب 'نعم' أو 'لا' 🙏"),
    },
    "followup": {
        "darija_latin": (
            "Salam {first_name} 👋 Hna {shop} mrra khra. Mazal ma jawbtinach 3la commande dyalk "
            "({quantity}× {product}, {total} {currency}). Wach mazal bghiti nconfirmiwha? "
            "Ghir 'ah' wla 'la' w ana m3ak 🙏"),
        "darija_arabic": (
            "السلام {first_name} 👋 معاك {shop} مرة أخرى. مازال ما جاوبتينا على الطلب ديالك "
            "({quantity}× {product}، {total} {currency}). واش مازال بغيتي نأكدوه؟ غير 'اه' ولا 'لا' 🙏"),
        "french": (
            "Bonjour {first_name} 👋 C'est {shop} à nouveau. Nous n'avons pas encore de réponse pour votre "
            "commande ({quantity}× {product}, {total} {currency}). La souhaitez-vous toujours ? "
            "Répondez 'oui' ou 'non' 🙏"),
        "english": (
            "Hi {first_name} 👋 It's {shop} again. We haven't heard back about your order "
            "({quantity}× {product}, {total} {currency}). Do you still want it? Reply 'yes' or 'no' 🙏"),
        "swahili": (
            "Habari {first_name} 👋 Ni {shop} tena. Bado hatujapata jibu kuhusu oda yako "
            "({quantity}× {product}, {total} {currency}). Bado unaihitaji? Jibu 'ndiyo' au 'hapana' 🙏"),
        "arabic": (
            "مرحبا {first_name} 👋 معكم {shop} مرة أخرى. لم نتلق ردا بخصوص طلبكم "
            "({quantity}× {product}، {total} {currency}). هل ما زلتم ترغبون به؟ أجيبوا ب 'نعم' أو 'لا' 🙏"),
    },
    "shipped": {
        "darija_latin": (
            "Salam {first_name} 📦 Commande dyalk ({product}) tsayfetat m3a {courier}. "
            "Numéro de suivi: {tracking_number}. Ghatwsl lik l {city} qrib, khlli tilifon dyalk m7lol 🙏"),
        "darija_arabic": (
            "السلام {first_name} 📦 الطلب ديالك ({product}) تصيفط مع {courier}. رقم التتبع: "
            "{tracking_number}. غادي يوصلك ل {city} قريب، خلي التيليفون ديالك محلول 🙏"),
        "french": (
            "Bonjour {first_name} 📦 Votre commande ({product}) a été expédiée avec {courier}. "
            "Numéro de suivi : {tracking_number}. Elle arrive bientôt à {city}, gardez votre téléphone "
            "allumé 🙏"),
        "english": (
            "Hi {first_name} 📦 Your order ({product}) has shipped with {courier}. Tracking number: "
            "{tracking_number}. It's on its way to {city}, please keep your phone on 🙏"),
        "swahili": (
            "Habari {first_name} 📦 Oda yako ({product}) imetumwa kupitia {courier}. Namba ya "
            "ufuatiliaji: {tracking_number}. Inaelekea {city}, tafadhali weka simu yako wazi 🙏"),
        "arabic": (
            "مرحبا {first_name} 📦 تم شحن طلبكم ({product}) عبر {courier}. رقم التتبع: "
            "{tracking_number}. في الطريق إلى {city}، يرجى إبقاء هاتفكم مفتوحا 🙏"),
    },
    "delivery_day": {
        "darija_latin": (
            "Salam {first_name} 🚚 Lyoma ghatwslek commande dyalk ({product}). Khlli tilifon dyalk "
            "m7lol 🙏 Taman: {total} {currency} cash."),
        "darija_arabic": (
            "السلام {first_name} 🚚 اليوم غادي توصلك الكوموند ديالك ({product}). خلي التيليفون ديالك "
            "محلول 🙏 الثمن: {total} {currency} كاش."),
        "french": (
            "Bonjour {first_name} 🚚 Votre commande ({product}) arrive aujourd'hui. Gardez votre "
            "téléphone allumé, s'il vous plaît. Montant à régler à la livraison : {total} {currency} 🙏"),
        "english": (
            "Hi {first_name} 🚚 Your order ({product}) arrives today. Please keep your phone on. "
            "Amount to pay on delivery: {total} {currency} 🙏"),
        "swahili": (
            "Habari {first_name} 🚚 Oda yako ({product}) inafika leo. Tafadhali weka simu yako wazi. "
            "Kiasi cha kulipa unapopokea: {total} {currency} 🙏"),
        "arabic": (
            "مرحبا {first_name} 🚚 طلبكم ({product}) سيصل اليوم. يرجى إبقاء هاتفكم مفتوحا. "
            "المبلغ المستحق عند التسليم: {total} {currency} 🙏"),
    },
    "review_request": {
        "darija_latin": (
            "Salam {first_name} 😊 Chokran 3la thiqtek f {shop}! Wach 3jebek {product}? Ila 3jebek, "
            "sifet lina tswira wla chi kelma 3la tjribtek, ghatfre7na bzzaf 🙏"),
        "darija_arabic": (
            "السلام {first_name} 😊 شكرا على ثقتك فـ {shop}! واش عجبك {product}؟ إلا عجبك، صيفط لينا "
            "تصويرة ولا شي كلمة على التجربة ديالك، غادي تفرحنا بزاف 🙏"),
        "french": (
            "Bonjour {first_name} 😊 Merci pour votre confiance en {shop} ! Votre {product} vous plaît ? "
            "Si vous le souhaitez, envoyez-nous une photo ou un petit avis, cela nous aide énormément 🙏"),
        "english": (
            "Hi {first_name} 😊 Thanks for ordering from {shop}! Are you happy with your {product}? "
            "If so, we'd love a photo or a short review, it helps a lot 🙏"),
        "swahili": (
            "Habari {first_name} 😊 Asante kwa kuagiza kutoka {shop}! Je, umeridhika na {product}? "
            "Ukipenda, tutumie picha au maoni mafupi, inatusaidia sana 🙏"),
        "arabic": (
            "مرحبا {first_name} 😊 شكرا لثقتكم بـ {shop}! هل أعجبكم {product}؟ يسعدنا أن ترسلوا لنا "
            "صورة أو رأيا قصيرا، فهذا يساعدنا كثيرا 🙏"),
    },
}

_PH = re.compile(r"\{([^{}]*)\}")


def default_body(kind: str, language: str | None) -> str:
    by_lang = DEFAULTS[kind]
    return by_lang.get(language or "", by_lang["english"])  # unknown language -> english


def unknown_placeholders(body: str) -> list[str]:
    """Placeholders in `body` that are not supported, in order of first appearance."""
    bad: list[str] = []
    for m in _PH.finditer(body):
        name = m.group(1).strip()
        if name not in PLACEHOLDERS and name not in bad:
            bad.append(name)
    return bad


def _fmt_total(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:.2f}"


def _s(v: Any) -> str:
    return "" if v is None else str(v)


def render_body(body: str, order: Any, shop_name: str | None = None) -> str:
    """Fills placeholders from the order. Missing values become '' (never 'None')."""
    name = _s(getattr(order, "customer_name", "")).strip()
    total = getattr(order, "total_price", None)
    values = {
        "first_name": name.split()[0] if name else "",
        "customer_name": name,
        "product": _s(getattr(order, "product_name", "")),
        "quantity": _s(getattr(order, "quantity", "")),
        "total": _fmt_total(total) if total is not None else "",
        "currency": _s(getattr(order, "currency", "")),
        "city": _s(getattr(order, "city", "")),
        "shop": _s(shop_name if shop_name is not None else get_settings().shop_name),
        "order_id": _s(getattr(order, "external_id", "")),
        "courier": _s(getattr(order, "courier", "")),
        "tracking_number": _s(getattr(order, "tracking_number", "")),
    }
    out = _PH.sub(lambda m: values.get(m.group(1).strip(), ""), body)
    return re.sub(r"[ \t]{2,}", " ", out).strip()


def render_message(kind: str, order: Any, language: str | None, shop_name: str | None = None,
                   override: str | None = None) -> str:
    return render_body(override if override else default_body(kind, language), order, shop_name)


def render_confirmation(order: Any, language: str | None, shop_name: str | None = None) -> str:
    """Short, warm confirmation request. Unknown language falls back to english."""
    return render_message("confirmation", order, language, shop_name)
