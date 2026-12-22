"""Multilingual reply drafter in English, Hindi, Hinglish, Bangla, and Banglish."""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from app.settings import load_settings

TEMPLATES: dict[str, dict[str, str]] = {
    "en": {
        "security_incident": (
            "Hi {name},\n\n"
            "Thank you for alerting us on ticket {ticket_number}. We have escalated this to our Security team "
            "as urgent and are reviewing recent logins, active sessions, and API keys on your account.\n\n"
            "Please do not click any suspicious links and let us know if you notice any other unauthorized changes.\n\n"
            "Regards,\nCehpoint Support"
        ),
        "billing": (
            "Hi {name},\n\n"
            "Thank you for reaching out regarding {ticket_number}. Our Billing team is checking your recent "
            "transaction and invoice records now.\n\n"
            "If a duplicate charge or failed debit is confirmed, we will initiate the refund or share your GST invoice shortly.\n\n"
            "Regards,\nCehpoint Support"
        ),
        "technical": (
            "Hi {name},\n\n"
            "Thanks for reporting this issue under {ticket_number}. Our Technical Support team is reproducing "
            "the error and checking server logs.\n\n"
            "We will update you shortly with a fix or next troubleshooting steps.\n\n"
            "Regards,\nCehpoint Support"
        ),
        "account": (
            "Hi {name},\n\n"
            "We received your account request under {ticket_number}. Our Account team is verifying your workspace "
            "details so we can update access safely.\n\n"
            "We will get back to you shortly.\n\n"
            "Regards,\nCehpoint Support"
        ),
        "other": (
            "Hi {name},\n\n"
            "Thank you for contacting us (ticket {ticket_number}). We have received your message and routed it "
            "to the right team. We will respond with an update soon.\n\n"
            "Regards,\nCehpoint Support"
        ),
    },
    "hi": {
        "security_incident": (
            "नमस्ते {name},\n\n"
            "टिकट {ticket_number} के माध्यम से हमें सूचित करने के लिए धन्यवाद। हमने इसे तुरंत अपनी सिक्योरिटी टीम को "
            "अर्जेंट प्राथमिकता पर भेज दिया है और आपके अकाउंट के लॉगिन व सेशन की जांच शुरू कर दी है।\n\n"
            "कृपया किसी भी संदिग्ध लिंक पर क्लिक न करें। जांच पूरी होते ही हम आपको अपडेट देंगे।\n\n"
            "धन्यवाद,\nCehpoint सपोर्ट टीम"
        ),
        "billing": (
            "नमस्ते {name},\n\n"
            "टिकट {ticket_number} के लिए धन्यवाद। हमारी बिलिंग टीम आपके पेमेंट और इनवॉइस विवरण की जांच कर रही है।\n\n"
            "यदि अतिरिक्त राशि कटी है तो जल्द ही रिफंड या GST बिल उपलब्ध कराया जाएगा।\n\n"
            "धन्यवाद,\nCehpoint सपोर्ट टीम"
        ),
        "technical": (
            "नमस्ते {name},\n\n"
            "टिकट {ticket_number} में समस्या बताने के लिए धन्यवाद। हमारी टेक्निकल टीम एरर लॉग्स की जांच कर रही है "
            "और जल्द ही समाधान के साथ आपसे संपर्क करेगी।\n\n"
            "धन्यवाद,\nCehpoint सपोर्ट टीम"
        ),
        "account": (
            "नमस्ते {name},\n\n"
            "टिकट {ticket_number} के लिए धन्यवाद। हमारी अकाउंट टीम आपके वर्कस्पेस और एक्सेस अनुरोध की जांच कर रही है। "
            "वेरिफिकेशन के बाद हम जल्द ही अपडेट देंगे।\n\n"
            "धन्यवाद,\nCehpoint सपोर्ट टीम"
        ),
        "other": (
            "नमस्ते {name},\n\n"
            "हमसे संपर्क करने के लिए धन्यवाद (टिकट {ticket_number})। आपका संदेश संबंधित टीम को भेज दिया गया है "
            "और हम जल्द ही उत्तर देंगे।\n\n"
            "धन्यवाद,\nCehpoint सपोर्ट टीम"
        ),
    },
    "hi-latn": {
        "security_incident": (
            "Hi {name},\n\n"
            "Ticket {ticket_number} share karne ke liye thanks. Humne isko urgent priority pe Security team ko "
            "bhej diya hai aur aapke account ke recent logins aur sessions check kar rahe hain.\n\n"
            "Please kisi suspicious link pe click na karein, hum jaldi update denge.\n\n"
            "Regards,\nCehpoint Support"
        ),
        "billing": (
            "Hi {name},\n\n"
            "Ticket {ticket_number} ke liye thanks. Hamari Billing team aapke payment aur invoice details check kar rahi hai.\n\n"
            "Agar extra paisa kata hai to refund ya GST bill jaldi share kiya jayega.\n\n"
            "Regards,\nCehpoint Support"
        ),
        "technical": (
            "Hi {name},\n\n"
            "Ticket {ticket_number} me issue batane ke liye thanks. Hamari Technical team error logs check kar rahi hai "
            "aur jaldi fix ke sath update karegi.\n\n"
            "Regards,\nCehpoint Support"
        ),
        "account": (
            "Hi {name},\n\n"
            "Ticket {ticket_number} ke liye thanks. Hamari Account team aapke access request ko verify kar rahi hai "
            "aur jaldi aapko update degi.\n\n"
            "Regards,\nCehpoint Support"
        ),
        "other": (
            "Hi {name},\n\n"
            "Contact karne ke liye thanks (ticket {ticket_number}). Aapka message sahi team ko bhej diya gaya hai, "
            "hum jaldi reply karenge.\n\n"
            "Regards,\nCehpoint Support"
        ),
    },
    "bn": {
        "security_incident": (
            "নমস্কার {name},\n\n"
            "টিকিট {ticket_number}-এর মাধ্যমে জানানোর জন্য ধন্যবাদ। আমরা বিষয়টি জরুরি ভিত্তিতে আমাদের সিকিউরিটি টিমের কাছে "
            "পাঠিয়েছি এবং আপনার অ্যাকাউন্টের সাম্প্রতিক লগইন ও সেশন পরীক্ষা করছি।\n\n"
            "অনুগ্রহ করে কোনো সন্দেহজনক লিংকে ক্লিক করবেন না। আমরা খুব শীঘ্রই আপডেট জানাব।\n\n"
            "ধন্যবাদ,\nCehpoint সাপোর্ট টিম"
        ),
        "billing": (
            "নমস্কার {name},\n\n"
            "টিকিট {ticket_number}-এর জন্য ধন্যবাদ। আমাদের বিলিং টিম আপনার পেমেন্ট ও ইনভয়েস রেকর্ড যাচাই করছে।\n\n"
            "বাড়তি টাকা কাটা হয়ে থাকলে দ্রুত রিফান্ড বা GST বিল পাঠানো হবে।\n\n"
            "ধন্যবাদ,\nCehpoint সাপোর্ট টিম"
        ),
        "technical": (
            "নমস্কার {name},\n\n"
            "টিকিট {ticket_number}-এ সমস্যাটি জানানোর জন্য ধন্যবাদ। আমাদের টেকনিক্যাল টিম এরর লগ পরীক্ষা করছে "
            "এবং শীঘ্রই সমাধান নিয়ে জানাবে।\n\n"
            "ধন্যবাদ,\nCehpoint সাপোর্ট টিম"
        ),
        "account": (
            "নমস্কার {name},\n\n"
            "টিকিট {ticket_number}-এর জন্য ধন্যবাদ। আমাদের অ্যাকাউন্ট টিম আপনার অনুরোধটি যাচাই করছে এবং "
            "খুব তাড়াতাড়ি আপডেট দেবে।\n\n"
            "ধন্যবাদ,\nCehpoint সাপোর্ট টিম"
        ),
        "other": (
            "নমস্কার {name},\n\n"
            "যোগাযোগ করার জন্য ধন্যবাদ (টিকিট {ticket_number})। আপনার বার্তাটি সঠিক টিমের কাছে পাঠানো হয়েছে, "
            "আমরা শীঘ্রই উত্তর দেব।\n\n"
            "ধন্যবাদ,\nCehpoint সাপোর্ট টিম"
        ),
    },
    "bn-latn": {
        "security_incident": (
            "Hello {name},\n\n"
            "Ticket {ticket_number} e janabar jonno dhonnobad. Amra eta urgent hisebe Security team ke pathiyechi "
            "ar apnar account er recent login o session check korchi.\n\n"
            "Please kono suspicious link e click korben na, amra khub taratari update debo.\n\n"
            "Regards,\nCehpoint Support"
        ),
        "billing": (
            "Hello {name},\n\n"
            "Ticket {ticket_number} er jonno dhonnobad. Amader Billing team apnar payment ar invoice check korche.\n\n"
            "Extra taka kete thakle taratari refund ba GST bill pathiye dewa hobe.\n\n"
            "Regards,\nCehpoint Support"
        ),
        "technical": (
            "Hello {name},\n\n"
            "Ticket {ticket_number} e problem ta janabar jonno dhonnobad. Amader Technical team error logs check korche "
            "ar khub taratari solution niye janabe.\n\n"
            "Regards,\nCehpoint Support"
        ),
        "account": (
            "Hello {name},\n\n"
            "Ticket {ticket_number} er jonno dhonnobad. Amader Account team apnar access request verify korche "
            "ar taratari update debe.\n\n"
            "Regards,\nCehpoint Support"
        ),
        "other": (
            "Hello {name},\n\n"
            "Contact korar jonno dhonnobad (ticket {ticket_number}). Apnar message thik team er kache pathano hoyeche, "
            "amra taratari reply debo.\n\n"
            "Regards,\nCehpoint Support"
        ),
    },
}


def _try_llm_draft(
    customer_name: str,
    ticket_number: str,
    language: str,
    category: str,
    subject: str,
    customer_message: str,
) -> str | None:
    """Call configured OpenAI-compatible endpoint if llm_api mode is enabled."""
    settings = load_settings()
    if settings.classifier_mode != "llm_api" or not settings.llm_endpoint or not settings.llm_api_key:
        return None

    prompt = (
        f"Draft a concise, polite customer support reply in language '{language}' "
        f"for ticket {ticket_number} (category: {category}). Customer name: {customer_name}. "
        f"Subject: {subject}\nMessage: {customer_message}"
    )
    payload = json.dumps(
        {
            "model": settings.llm_model or "gpt-4o-mini",
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        settings.llm_endpoint,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {settings.llm_api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return str(data["choices"][0]["message"]["content"]).strip()
    except (urllib.error.URLError, KeyError, IndexError, ValueError):
        return None


def draft_reply(
    customer_name: str,
    ticket_number: str,
    language: str,
    category: str,
    subject: str = "",
    customer_message: str = "",
) -> str:
    """Generate an editable reply draft in the customer's language."""
    llm_text = _try_llm_draft(
        customer_name=customer_name,
        ticket_number=ticket_number,
        language=language,
        category=category,
        subject=subject,
        customer_message=customer_message,
    )
    if llm_text:
        return llm_text

    lang_templates = TEMPLATES.get(language, TEMPLATES["en"])
    template = lang_templates.get(category, lang_templates["other"])
    return template.format(name=customer_name, ticket_number=ticket_number)
