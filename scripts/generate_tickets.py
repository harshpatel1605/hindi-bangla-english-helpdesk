"""Generate 600 labelled synthetic support tickets across English, Hindi, Hinglish, Bangla, and Banglish."""

from __future__ import annotations

import csv
import json
import random
from pathlib import Path

RNG = random.Random(42)

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "data"

QUEUE_BY_CATEGORY = {
    "security_incident": "security",
    "billing": "billing",
    "technical": "technical",
    "account": "account",
    "other": "general",
}

NAMES = [
    "Aarav Sharma", "Ananya Chatterjee", "Rohan Verma", "Sohini Banerjee",
    "Vikramaditya Sen", "Priya Nair", "Debashish Roy", "Neha Gupta",
    "Arjun Mukherjee", "Kavita Iyer", "Subhajit Das", "Meera Kulkarni",
    "Siddharth Bose", "Rituparna Ghosh", "Aditya Joshi", "Tanushree Dutta",
    "Karan Malhotra", "Moumita Paul", "Nikhil Kapoor", "Shreya Chakraborty",
    "Rahul Deshmukh", "Poulomi Sarkar", "Varun Mehta", "Ipsita Mondal",
    "Deepak Tiwari", "Riya Bhattacharya", "Saurav Ganguly", "Pooja Agarwal",
    "Abhishek Mishra", "Swati Basu",
]

DOMAINS = ["gmail.com", "outlook.com", "yahoo.co.in", "company.in", "workmail.in"]
PLANS = ["Starter", "Growth", "Business", "Enterprise"]
AMOUNTS = ["499", "999", "1,499", "2,999", "4,500", "7,200", "12,000"]
ERROR_CODES = ["ERR_502", "AUTH_401", "TIMEOUT_504", "SYNC_429", "DB_CONN_ERR"]
BROWSERS = ["Chrome", "Firefox", "Safari", "Edge"]
OS_LIST = ["Windows 11", "macOS", "Ubuntu 24.04", "Android 14"]
TIMEFRAMES = ["this morning", "two hours ago", "yesterday evening", "since Monday", "15 minutes ago"]
TIMEFRAMES_HI = ["आज सुबह", "दो घंटे पहले", "कल शाम", "सोमवार से", "15 मिनट पहले"]
TIMEFRAMES_HL = ["aaj subah", "2 ghante pehle", "kal shaam", "Monday se", "15 min pehle"]
TIMEFRAMES_BN = ["আজ সকালে", "দুই ঘণ্টা আগে", "গতকাল সন্ধ্যায়", "সোমবার থেকে", "১৫ মিনিট আগে"]
TIMEFRAMES_BL = ["aaj sokale", "2 ghonta age", "gotokal sondhay", "Monday theke", "15 min age"]

# Format per scenario: (subject_template, body_template, urgency)
SCENARIOS: dict[str, dict[str, list[tuple[str, str, str]]]] = {
    "en": {
        "billing": [
            ("Double charge on invoice #{inv}", "Hi team, I noticed my card was charged Rs. {amt} twice for the {plan} plan {time}. Please refund the duplicate transaction.", "high"),
            ("GST invoice missing for {plan} renewal", "Hello, we renewed our {plan} subscription for Rs. {amt} {time} but the GST invoice PDF is not showing in billing history.", "medium"),
            ("Payment failed but amount debited", "My UPI payment of Rs. {amt} failed on checkout {time}, yet the money left my bank account. Need this checked.", "high"),
            ("Upgrade to {plan} plan billing query", "Could you clarify if upgrading to {plan} mid-cycle prorates the Rs. {amt} fee? No rush, just planning next month.", "low"),
            ("Auto-renewal charged after cancellation", "I cancelled our {plan} plan last week, still got billed Rs. {amt} {time}. Please stop future charges and refund.", "urgent"),
            ("Need to update billing address and GSTIN", "Please update our company GSTIN on invoice #{inv} for the {plan} plan before our audit next week.", "low"),
        ],
        "technical": [
            ("Dashboard throwing {err} on {browser}", "Whenever I open the analytics tab on {browser} ({os}), the page freezes and shows {err}. Started {time}.", "high"),
            ("Webhook retries failing silently", "Our order webhook stopped receiving payloads {time}. Logs show {err} on your endpoint.", "urgent"),
            ("CSV export times out for large reports", "Trying to export 3 months of records on {os} fails with {err}. Smaller date ranges work fine.", "medium"),
            ("API rate limit hitting early on {plan}", "We are on the {plan} plan and seeing {err} even though we only send ~30 requests per minute.", "medium"),
            ("Mobile layout overlapping on {os}", "The sidebar menu covers the submit button on {os} {browser}. Minor UI issue but hard to tap.", "low"),
            ("SSO login redirect loop", "Staff members using {browser} get stuck in a redirect loop after SAML auth since {time}. Blocking everyone.", "urgent"),
        ],
        "security_incident": [
            ("Account hacked — unknown logins from abroad", "Urgent! My admin account was hacked {time}. Someone changed recovery email and created API keys I do not recognise.", "urgent"),
            ("Ransomware alert on shared workspace files", "Our team received a ransomware note after a suspicious link was opened in a ticket attachment {time}. Please lock the tenant immediately.", "urgent"),
            ("Phishing emails sent using our domain", "Customers reported phishing emails claiming to be from our helpdesk {time}. Could our SMTP relay or API token be leaked?", "urgent"),
            ("Suspicious password reset requests", "I got 12 OTP and reset emails {time} that I did not trigger. Please check if someone is brute-forcing my account.", "high"),
            ("Exposed secret key in public logs", "We noticed a webhook secret appeared in client-side console logs on {browser}. Need immediate key rotation.", "urgent"),
            ("Unauthorized user added to {plan} workspace", "An unknown email was added as Admin to our {plan} workspace {time}. Please revoke their session and audit.", "urgent"),
        ],
        "account": [
            ("Locked out after 2FA phone change", "I switched phones {time} and lost my authenticator app. Can you help me verify identity and regain access?", "high"),
            ("Cannot invite new team member", "Trying to add a colleague to our {plan} workspace gives 'seat limit reached' even though we have 2 free seats.", "medium"),
            ("Need to transfer workspace ownership", "Our previous manager left the company. How do we transfer primary ownership of invoice #{inv} account?", "medium"),
            ("Update registered email address", "Please change my login email from old domain to my new work address. I still have access to both.", "low"),
            ("Deactivate old contractor accounts", "Could you confirm whether deactivating 3 contractor logins frees up seats on our {plan} billing?", "low"),
            ("Profile name not updating", "I saved my updated display name {time} on {browser}, but tickets still show the old name.", "low"),
        ],
        "other": [
            ("Feature request: dark mode for agent view", "Agents work night shifts and would really appreciate a dark theme option in the workspace.", "low"),
            ("Compliance certificate for vendor onboarding", "Our procurement team needs your SOC 2 or ISO summary document by Friday for vendor review.", "medium"),
            ("Training session for new support team", "We are onboarding 10 new agents on the {plan} plan next month. Do you offer a live walkthrough?", "low"),
            ("Feedback on recent UI update", "The new ticket queue layout feels much cleaner and faster on {browser}. Just wanted to share positive feedback!", "low"),
            ("Partnership inquiry from Kolkata agency", "We manage support for 15 regional clients and would like to discuss reseller pricing.", "medium"),
            ("Holiday support hours question", "Will your phone support be available during Durga Puja and Diwali holidays?", "low"),
        ],
    },
    "hi": {
        "billing": [
            ("इनवॉइस #{inv} पर दो बार पैसे कट गए", "नमस्ते, {time} मेरे कार्ड से {plan} प्लान के लिए ₹{amt} दो बार कट गए हैं। कृपया अतिरिक्त राशि रिफंड करें।", "high"),
            ("{plan} रिन्यूअल का GST बिल नहीं मिला", "हमने {time} ₹{amt} का भुगतान किया था, लेकिन बिलिंग सेक्शन में GST इनवॉइस डाउनलोड नहीं हो रहा है।", "medium"),
            ("UPI पेमेंट फेल हुआ पर पैसे कट गए", "{time} ₹{amt} का UPI पेमेंट फेल दिखा रहा है लेकिन बैंक से पैसे कट चुके हैं। कृपया जांच करें।", "high"),
            ("प्लान अपग्रेड करने पर शुल्क की जानकारी", "अगर हम महीने के बीच में {plan} प्लान पर अपग्रेड करें तो ₹{amt} में से कितना एडजस्ट होगा?", "low"),
            ("कैंसिल करने के बाद भी ऑटो-पेमेंट कट गया", "मैंने पिछले हफ्ते {plan} प्लान बंद कर दिया था, फिर भी {time} ₹{amt} कट गए। तुरंत रिफंड करें।", "urgent"),
            ("बिलिंग पता और GSTIN अपडेट करना है", "कृपया हमारे इनवॉइस #{inv} पर नया GSTIN नंबर जोड़ दें, ऑडिट के लिए ज़रूरी है।", "low"),
        ],
        "technical": [
            ("{browser} पर डैशबोर्ड में {err} एरर आ रहा है", "{time} से जब भी मैं {os} पर {browser} में रिपोर्ट खोलता हूँ, {err} दिखता है और पेज अटक जाता है।", "high"),
            ("वेबहुक (Webhook) काम नहीं कर रहा", "{time} से हमारे सर्वर पर कोई वेबहुक डेटा नहीं आ रहा है। लॉग में {err} आ रहा है।", "urgent"),
            ("बड़ी CSV फाइल एक्सपोर्ट नहीं हो रही", "{os} पर 3 महीने का डेटा डाउनलोड करने पर {err} एरर आ जाता है। छोटे डेटा में ठीक चलता है।", "medium"),
            ("{plan} प्लान में API लिमिट जल्दी खत्म हो रही है", "हम मिनट में सिर्फ 30 कॉल भेज रहे हैं, फिर भी {err} मिल रहा है।", "medium"),
            ("मोबाइल ब्राउज़र में बटन छुप रहा है", "{os} के {browser} में साइड मेन्यू के कारण सबमिट बटन ठीक से दबता नहीं है।", "low"),
            ("SSO लॉगिन बार-बार लूप में फंस रहा है", "{time} से पूरी टीम लॉगिन नहीं कर पा रही है, पेज बार-बार रीलोड हो रहा है।", "urgent"),
        ],
        "security_incident": [
            ("मेरा अकाउंट हैक हो गया है — अनजान लॉगिन", "तुरंत मदद करें! {time} किसी ने मेरा एडमिन अकाउंट हैक कर लिया और रिकवरी ईमेल बदल दिया है।", "urgent"),
            ("सिस्टम में रैनसमवेयर (Ransomware) अलर्ट दिख रहा है", "{time} एक अटैचमेंट खुलने के बाद फाइलें लॉक हो रही हैं और फिरौती का संदेश आया है। कृपया अकाउंट तुरंत फ्रीज़ करें।", "urgent"),
            ("हमारे नाम से फ़िशिंग ईमेल जा रहे हैं", "ग्राहकों को {time} हमारे डोमेन से नकली लिंक वाले ईमेल मिले हैं। लगता है API की लीक हुई है।", "urgent"),
            ("बिना पूछे बार-बार OTP आ रहे हैं", "{time} से मुझे लगातार पासवर्ड रीसेट के 10-12 OTP आ चुके हैं। कृपया अकाउंट सुरक्षित करें।", "high"),
            ("ब्राउज़र कंसोल में सीक्रेट की दिख रही है", "{browser} के नेटवर्क लॉग में हमारी प्राइवेट की साफ़ दिख रही है। इसे तुरंत बदलना होगा।", "urgent"),
            ("{plan} वर्कस्पेस में अनजान एडमिन जुड़ा है", "{time} किसी अनजान ईमेल को एडमिन बनाया गया है। कृपया उसका एक्सेस तुरंत हटाएं।", "urgent"),
        ],
        "account": [
            ("नया फोन लेने के बाद 2FA लॉक हो गया", "{time} मेरा पुराना फोन खराब हो गया और ऑथेंटिकेटर कोड नहीं मिल रहे। अकाउंट कैसे खोलूँ?", "high"),
            ("नए टीम मेंबर को इनवाइट नहीं कर पा रहे", "{plan} प्लान में 2 सीट खाली हैं, फिर भी नया यूज़र जोड़ने पर लिमिट फुल बता रहा है।", "medium"),
            ("अकाउंट ओनरशिप ट्रांसफर करनी है", "हमारे पुराने मैनेजर कंपनी छोड़ चुके हैं। इनवॉइस #{inv} वाले अकाउंट का ओनर कैसे बदलें?", "medium"),
            ("रजिस्टर्ड ईमेल बदलना है", "कृपया मेरा लॉगिन ईमेल पुराने पते से नए ऑफिस ईमेल पर अपडेट कर दें।", "low"),
            ("पुराने कॉन्ट्रैक्टर का लॉगिन बंद करना है", "क्या 3 पुराने यूज़र हटाने से हमारे {plan} बिल में सीटें खाली हो जाएंगी?", "low"),
            ("प्रोफाइल नाम अपडेट नहीं हो रहा", "{time} मैंने {browser} से नाम बदला था लेकिन टिकट पर अभी भी पुराना नाम दिख रहा है।", "low"),
        ],
        "other": [
            ("डार्क मोड फीचर का सुझाव", "रात की शिफ्ट में काम करने वाले एजेंट्स के लिए डार्क थीम बहुत मददगार होगी।", "low"),
            ("वेंडर रजिस्ट्रेशन के लिए सिक्योरिटी सर्टिफिकेट", "हमारी टीम को शुक्रवार तक आपका ISO या SOC 2 डॉक्यूमेंट चाहिए।", "medium"),
            ("नई टीम के लिए ट्रेनिंग सेशन", "अगले महीने 10 नए एजेंट जुड़ रहे हैं, क्या आप {plan} प्लान का डेमो दे सकते हैं?", "low"),
            ("नए अपडेट पर फीडबैक", "{browser} पर नया टिकट व्यू काफी तेज़ और साफ़ लग रहा है, बढ़िया काम!", "low"),
            ("पार्टनरशिप के लिए बात करनी है", "हम कई लोकल बिज़नेस के लिए सपोर्ट संभालते हैं और रीसेलर प्लान जानना चाहते हैं।", "medium"),
            ("त्योहारों के दौरान सपोर्ट टाइमिंग", "क्या दिवाली और दुर्गा पूजा की छुट्टियों में आपका फोन सपोर्ट चालू रहेगा?", "low"),
        ],
    },
    "hi-latn": {
        "billing": [
            ("Invoice #{inv} pe double paisa kat gaya", "Hi team, {time} mere card se {plan} plan ke Rs. {amt} do baar deduct ho gaye. Please extra amount refund kar do.", "high"),
            ("{plan} renewal ka GST bill nahi mila", "Maine {time} Rs. {amt} pay kiya tha par billing history me GST PDF show nahi ho raha.", "medium"),
            ("UPI payment fail hua par bank se kata", "{time} Rs. {amt} ka UPI fail dikha raha hai lekin account se paise kat chuke hain. Jaldi check karo.", "high"),
            ("Plan upgrade karne par kitna charge lagega", "Agar main mid-month {plan} plan pe switch karu to Rs. {amt} adjust hoga kya?", "low"),
            ("Cancel karne ke baad bhi auto-debit ho gaya", "Last week {plan} plan cancel kiya tha, fir bhi {time} Rs. {amt} kat gaya. Please turant refund karo.", "urgent"),
            ("Billing address aur GSTIN update karna hai", "Invoice #{inv} me hamara naya GSTIN add kar dijiye, audit ke liye chahiye.", "low"),
        ],
        "technical": [
            ("{browser} pe dashboard me {err} error aa raha", "{time} se {os} me {browser} kholne par {err} aa jata hai aur screen hang ho rahi hai.", "high"),
            ("Webhook kaam nahi kar raha hai", "{time} se hamare server pe webhook events nahi aa rahe. Logs me {err} dikh raha hai.", "urgent"),
            ("Badi CSV file export nahi ho rahi", "{os} pe 3 month ka data download karne par {err} aa raha hai. Chhota range chal jata hai.", "medium"),
            ("{plan} plan me API limit jaldi hit ho rahi", "Hum per minute sirf 30 request bhej rahe hain fir bhi {err} aa raha hai.", "medium"),
            ("Mobile pe submit button hide ho raha hai", "{os} ke {browser} me sidebar menu button ke upar aa jata hai, click nahi hota.", "low"),
            ("SSO login redirect loop me atak gaya", "{time} se koi bhi team member login nahi kar pa raha, page baar baar reload ho raha hai.", "urgent"),
        ],
        "security_incident": [
            ("Mera account hack ho gaya hai jaldi dekho", "Urgent! {time} kisi ne mera admin account hack kar liya aur recovery email change kar diya hai.", "urgent"),
            ("Workspace me ransomware alert aaya hai", "{time} ek suspicious attachment open hone ke baad files lock ho gayi aur ransom message aaya hai. Account turant lock karo!", "urgent"),
            ("Hamare domain se phishing mail ja rahe hain", "Clients ko {time} hamare naam se fake links wale email aaye hain. Shayad API key leak hui hai.", "urgent"),
            ("Bina wajah baar baar OTP aa rahe hain", "{time} se mujhe 10-12 password reset OTP aa chuke hain jo maine request nahi kiye.", "high"),
            ("Console logs me secret key dikh rahi hai", "{browser} inspect karne pe webhook secret key dikh rahi hai. Please turant rotate karo.", "urgent"),
            ("{plan} workspace me unknown admin add hua", "{time} kisi anjaan email ko Admin bana diya gaya hai. Turant session revoke karo.", "urgent"),
        ],
        "account": [
            ("Phone change hone se 2FA lock ho gaya", "{time} maine naya phone liya aur authenticator app chala gaya. Account recover kaise karu?", "high"),
            ("Naye team member ko invite nahi kar pa rahe", "{plan} workspace me 2 seat khali hain fir bhi 'limit reached' dikha raha hai.", "medium"),
            ("Account ownership transfer karni hai", "Hamare purane lead company chhod chuke hain. Invoice #{inv} wale account ka owner kaise change karein?", "medium"),
            ("Registered email ID change karni hai", "Please mera login email purane se naye work email pe shift kar dijiye.", "low"),
            ("Purane contractor ka login hatana hai", "3 purane user deactivate karne se {plan} plan me seat free ho jayegi kya?", "low"),
            ("Profile name update nahi ho raha", "{time} {browser} se naam save kiya tha par abhi bhi purana naam dikh raha hai.", "low"),
        ],
        "other": [
            ("Dark mode ka feature chahiye", "Night shift agents ke liye dashboard me dark theme add kar doge to bahut helpful hoga.", "low"),
            ("Vendor onboarding ke liye compliance doc", "Procurement team ko Friday tak aapka ISO/SOC2 certificate chahiye.", "medium"),
            ("Nayi team ke liye demo session", "Next month 10 naye agents join kar rahe hain, {plan} plan ka walkthrough milega kya?", "low"),
            ("Naya UI update bahut achha laga", "{browser} pe naya queue layout kaafi fast aur clean lag raha hai. Good job!", "low"),
            ("Reseller partnership ke baare me baat", "Hum 15 clients ka support dekhte hain aur agency pricing janna chahte hain.", "medium"),
            ("Festival holidays me support timing", "Kya Diwali aur Puja holidays pe phone support available rahega?", "low"),
        ],
    },
    "bn": {
        "billing": [
            ("ইনভয়েস #{inv}-এ দুবার টাকা কেটে নিয়েছে", "নমস্কার, {time} আমার কার্ড থেকে {plan} প্ল্যানের জন্য ₹{amt} দুবার কেটে নেওয়া হয়েছে। দয়া করে বাড়তি টাকা ফেরত দিন।", "high"),
            ("{plan} রিনিউয়ালের GST বিল পাওয়া যাচ্ছে না", "আমরা {time} ₹{amt} পেমেন্ট করেছি, কিন্তু বিলিং হিস্ট্রিতে GST ইনভয়েস দেখা যাচ্ছে না।", "medium"),
            ("UPI পেমেন্ট ফেল হয়েছে কিন্তু টাকা কেটেছে", "{time} ₹{amt} টাকার UPI পেমেন্ট ফেল দেখাচ্ছে অথচ ব্যাংক থেকে টাকা কেটে নিয়েছে। একটু দেখুন।", "high"),
            ("প্ল্যান আপগ্রেড করলে খরচ কেমন হবে", "মাসের মাঝামাঝি {plan} প্ল্যানে গেলে ₹{amt} টাকা কি অ্যাডজাস্ট করা হবে?", "low"),
            ("ক্যানসেল করার পরও অটো-রিনিউয়াল কেটেছে", "গত সপ্তাহে {plan} প্ল্যান বন্ধ করেছিলাম, তবুও {time} ₹{amt} কেটে নিয়েছে। দ্রুত রিফান্ড করুন।", "urgent"),
            ("বিলিং ঠিকানা ও GSTIN আপডেট করতে চাই", "দয়া করে ইনভয়েস #{inv}-এ আমাদের নতুন GSTIN নম্বর যোগ করুন, অডিটের জন্য দরকার।", "low"),
        ],
        "technical": [
            ("{browser}-এ ড্যাশবোর্ডে {err} এরর দেখাচ্ছে", "{time} থেকে {os}-এ {browser} খুললেই {err} এরর আসছে এবং পেজ আটকে যাচ্ছে।", "high"),
            ("ওয়েবহুক (Webhook) কাজ করছে না", "{time} থেকে আমাদের সার্ভারে কোনো ওয়েবহুক ডেটা আসছে না। লগে {err} দেখাচ্ছে।", "urgent"),
            ("বড় CSV ফাইল এক্সপোর্ট হচ্ছে না", "{os}-এ ৩ মাসের রিপোর্ট নামাতে গেলে {err} এরর দিচ্ছে। ছোট ডেটা কাজ করছে।", "medium"),
            ("{plan} প্ল্যানে API লিমিট তাড়াতাড়ি শেষ হচ্ছে", "আমরা মিনিটে মাত্র ৩০টা রিকোয়েস্ট পাঠাচ্ছি, তবুও {err} দেখাচ্ছে।", "medium"),
            ("মোবাইলে সাবমিট বাটন ঢাকা পড়ে যাচ্ছে", "{os}-এর {browser}-এ সাইড মেনুর নিচে বাটনটা ঢুকে যাচ্ছে, চাপ দেওয়া যাচ্ছে না।", "low"),
            ("SSO লগইন রিডাইরেক্ট লুপে আটকে আছে", "{time} থেকে টিমের কেউ লগইন করতে পারছে না, পেজ বারবার রিলোড হচ্ছে।", "urgent"),
        ],
        "security_incident": [
            ("আমার অ্যাকাউন্ট হ্যাক হয়েছে — অজানা লগইন", "জরুরি সাহায্য চাই! {time} কেউ আমার অ্যাডমিন অ্যাকাউন্ট হ্যাক করে রিকভারি ইমেইল বদলে দিয়েছে।", "urgent"),
            ("ওয়ার্কস্পেসে র‍্যানসমওয়্যার (Ransomware) অ্যালার্ট", "{time} একটি সন্দেহজনক লিংক খোলার পর ফাইল লক হয়ে যাচ্ছে এবং মুক্তিপণ চাওয়া হচ্ছে। অ্যাকাউন্ট এখনই বন্ধ করুন!", "urgent"),
            ("আমাদের ডোমেইন থেকে ফিশিং মেইল যাচ্ছে", "গ্রাহকরা {time} আমাদের নামে ভুয়া লিংকসহ ইমেইল পেয়েছে। মনে হয় API কী ফাঁস হয়েছে।", "urgent"),
            ("অকারণে বারবার OTP ও রিসেট মেইল আসছে", "{time} থেকে আমি ১২টি পাসওয়ার্ড রিসেট ইমেইল পেয়েছি যা আমি পাঠাইনি।", "high"),
            ("কনসোল লগে সিক্রেট কী দেখা যাচ্ছে", "{browser}-এর লগে আমাদের প্রাইভেট ওয়েবহুক কী স্পষ্ট দেখা যাচ্ছে। দ্রুত কী পরিবর্তন করুন।", "urgent"),
            ("{plan} ওয়ার্কস্পেসে অজানা অ্যাডমিন যুক্ত হয়েছে", "{time} একজন অপরিচিত ব্যক্তিকে অ্যাডমিন করা হয়েছে। দয়া করে এখনই তার অ্যাক্সেস সরান।", "urgent"),
        ],
        "account": [
            ("ফোন বদলানোর পর 2FA লক হয়ে গেছে", "{time} আমার পুরোনো ফোন নষ্ট হয়ে গেছে এবং অথেনটিকেটর কোড পাচ্ছি না। কীভাবে লগইন করব?", "high"),
            ("নতুন টিম মেম্বার যোগ করতে পারছি না", "{plan} প্ল্যানে ২টি সিট খালি থাকলেও নতুন ইউজার যোগ করতে গেলে লিমিট ফুল দেখাচ্ছে।", "medium"),
            ("অ্যাকাউন্টের মালিকানা বদলাতে চাই", "আমাদের আগের ম্যানেজার চাকরি ছেড়েছেন। ইনভয়েস #{inv} অ্যাকাউন্টের ওনার কীভাবে বদলাব?", "medium"),
            ("লগইন ইমেইল পরিবর্তন করতে চাই", "দয়া করে আমার পুরোনো ইমেইলের বদলে নতুন অফিস ইমেইল সেট করে দিন।", "low"),
            ("পুরোনো কন্ট্রাক্টরের অ্যাকাউন্ট বন্ধ করতে চাই", "৩ জন পুরোনো ইউজার সরিয়ে দিলে কি {plan} প্ল্যানে সিট খালি হবে?", "low"),
            ("প্রোফাইলের নাম আপডেট হচ্ছে না", "{time} {browser} থেকে নাম বদলেছি, কিন্তু টিকিটে এখনো পুরোনো নামই দেখাচ্ছে।", "low"),
        ],
        "other": [
            ("এজেন্টদের জন্য ডার্ক মোড ফিচার চাই", "রাতের শিফটে কাজ করার জন্য ডার্ক থিম থাকলে খুব সুবিধা হতো।", "low"),
            ("ভেন্ডর অনবোর্ডিংয়ের জন্য সিকিউরিটি ডকুমেন্ট", "আমাদের প্রকিউরমেন্ট টিমের শুক্রবারের মধ্যে আপনার ISO/SOC2 সার্টিফিকেট দরকার।", "medium"),
            ("নতুন টিমের জন্য ট্রেনিং সেশন", "আগামী মাসে ১০ জন নতুন এজেন্ট যোগ দিচ্ছে, {plan} প্ল্যানের ওপর কি একটা ডেমো পাওয়া যাবে?", "low"),
            ("নতুন UI আপডেট দারুণ হয়েছে", "{browser}-এ নতুন টিকিট কিউ ডিজাইনটা অনেক দ্রুত আর পরিষ্কার লাগছে।", "low"),
            ("পার্টনারশিপ নিয়ে কথা বলতে চাই", "আমরা কলকাতার ১৫টি ক্লায়েন্টের সাপোর্ট দেখি, রিসেলার প্রাইসিং নিয়ে কথা বলতে চাই।", "medium"),
            ("পুজোর ছুটিতে সাপোর্ট সময়সূচি", "দুর্গাপূজা ও দীপাবলির ছুটিতে কি আপনাদের ফোন সাপোর্ট খোলা থাকবে?", "low"),
        ],
    },
    "bn-latn": {
        "billing": [
            ("Invoice #{inv} te 2 bar taka kete niyeche", "Hello team, {time} amar card theke {plan} plan er jonno Rs. {amt} dubar kete niyeche. Please extra taka ta refund korun.", "high"),
            ("{plan} renewal er GST bill pacchi na", "Amra {time} Rs. {amt} pay korechi kintu billing history te GST PDF show korche na.", "medium"),
            ("UPI payment fail hoyeche kintu taka keteche", "{time} Rs. {amt} er UPI fail dekhacche kintu bank theke taka kete geche. Ektu check korun.", "high"),
            ("Plan upgrade korle koto charge lagbe", "Maser majhkhan e {plan} plan e shift korle ki Rs. {amt} adjust hobe?", "low"),
            ("Cancel korar por o auto-debit hoyeche", "Gotokal soptah e {plan} plan cancel korechilam, tao {time} Rs. {amt} kete niyeche. Please turant refund din.", "urgent"),
            ("Billing address ar GSTIN update korte chai", "Invoice #{inv} e amader notun GSTIN add kore din, audit er jonno lagbe.", "low"),
        ],
        "technical": [
            ("{browser} e dashboard e {err} error asche", "{time} theke {os} e {browser} khullei {err} error dekhacche ar page hang hocche.", "high"),
            ("Webhook kaj korche na ekdom", "{time} theke amader server e kono webhook data asche na. Logs e {err} dekhacche.", "urgent"),
            ("Boro CSV file export hocche na", "{os} e 3 maser data download korte gele {err} error asche. Choto range thik ache.", "medium"),
            ("{plan} plan e API limit taratari sesh hocche", "Amra minute e matro 30 ta request pathacchi tao {err} error dicche.", "medium"),
            ("Mobile browser e submit button dhaka poreche", "{os} er {browser} e sidebar menu button er opor chole asche, click hocche na.", "low"),
            ("SSO login redirect loop e atke geche", "{time} theke team er keu login korte parche na, page bar bar reload hocche.", "urgent"),
        ],
        "security_incident": [
            ("Amar account hack hoye geche urgent help", "Urgent! {time} keu amar admin account hack kore recovery email change kore diyeche.", "urgent"),
            ("Workspace e ransomware alert dekhacche", "{time} ekta suspicious link open korar por file lock hoye geche ar ransom note asche. Account ekhoni freeze korun!", "urgent"),
            ("Amader domain theke phishing mail jacche", "Customer ra {time} amader naam e fake link wala email peyeche. Mone hoy API key leak hoyeche.", "urgent"),
            ("Karon charai bar bar OTP asche", "{time} theke amar kache 12 ta password reset OTP eseche ja ami pathaini. Please check korun.", "high"),
            ("Console log e secret key dekha jacche", "{browser} console e amader private webhook key dekha jacche. Ekhoni rotate korte hobe.", "urgent"),
            ("{plan} workspace e unknown admin add hoyeche", "{time} ekta ochena email ke Admin kora hoyeche. Ekhoni tar access remove korun.", "urgent"),
        ],
        "account": [
            ("Phone change korar por 2FA lock hoyeche", "{time} amar purono phone nosto hoye geche ar authenticator code pacchi na. Kivabe login korbo?", "high"),
            ("Notun team member invite korte parchi na", "{plan} workspace e 2 to seat khali ache tao 'limit reached' dekhacche.", "medium"),
            ("Account ownership transfer korte chai", "Amader ager manager company cherechen. Invoice #{inv} account er owner kivabe change korbo?", "medium"),
            ("Login email change korte chai", "Please amar purono email soriye notun office email set kore din.", "low"),
            ("Purono contractor er login off korte chai", "3 jon purono user deactivate korle ki {plan} plan e seat free hobe?", "low"),
            ("Profile name update hocche na", "{time} {browser} theke naam save korechi kintu ekhono purono naam dekhacche.", "low"),
        ],
        "other": [
            ("Agent der jonno dark mode feature chai", "Night shift e kaj korar jonno dashboard e dark theme dile khub bhalo hoto.", "low"),
            ("Vendor onboarding er jonno compliance doc", "Amader procurement team er Friday er moddhe apnader ISO/SOC2 certificate dorkar.", "medium"),
            ("Notun team er jonno training session", "Next month 10 jon notun agent join korche, {plan} plan er ekta demo dewa jabe ki?", "low"),
            ("Notun UI update ta darun hoyeche", "{browser} e notun ticket queue design ta onek fast ar clean lagche.", "low"),
            ("Partnership niye kotha bolte chai", "Amra 15 ta client er support dekhi, reseller pricing niye kotha bolte chai.", "medium"),
            ("Pujor chuti te support timing ki hobe", "Durga Puja ar Diwali te ki apnader phone support khola thakbe?", "low"),
        ],
    },
}

TIME_MAP = {
    "en": TIMEFRAMES,
    "hi": TIMEFRAMES_HI,
    "hi-latn": TIMEFRAMES_HL,
    "bn": TIMEFRAMES_BN,
    "bn-latn": TIMEFRAMES_BL,
}

SCRIPT_MAP = {
    "en": "Latin",
    "hi": "Devanagari",
    "hi-latn": "Latin",
    "bn": "Bengali",
    "bn-latn": "Latin",
}

GREETINGS = {
    "en": ["", "Hi Support, ", "Hello, ", "Team, "],
    "hi": ["", "नमस्ते टीम, ", "हेल्पडेस्क टीम, ", "कृपया ध्यान दें, "],
    "hi-latn": ["", "Hi team, ", "Hello support, ", "Bhaiya please dekho, "],
    "bn": ["", "নমস্কার টিম, ", "হ্যালো সাপোর্ট, ", "দয়া করে দেখুন, "],
    "bn-latn": ["", "Hello team, ", "Hi support, ", "Dada ektu dekhun, "],
}


def generate_tickets() -> list[dict[str, str]]:
    """Generate 600 balanced synthetic tickets (120 per language variant, 24 per category)."""
    tickets: list[dict[str, str]] = []
    idx = 1

    for lang in ["en", "hi", "hi-latn", "bn", "bn-latn"]:
        for category in ["billing", "technical", "security_incident", "account", "other"]:
            scenarios = SCENARIOS[lang][category]
            # 24 tickets per (language, category) = 4 cycles over 6 scenarios with varied slots
            for rep in range(24):
                subj_tpl, body_tpl, urgency = scenarios[rep % len(scenarios)]
                name = NAMES[(idx + rep * 3) % len(NAMES)]
                handle = name.lower().replace(" ", ".")
                email = f"{handle}{RNG.randint(10, 99)}@{RNG.choice(DOMAINS)}"

                fmt_args = {
                    "inv": f"INV-{RNG.randint(1040, 9890)}",
                    "amt": RNG.choice(AMOUNTS),
                    "plan": RNG.choice(PLANS),
                    "err": RNG.choice(ERROR_CODES),
                    "browser": RNG.choice(BROWSERS),
                    "os": RNG.choice(OS_LIST),
                    "time": RNG.choice(TIME_MAP[lang]),
                }

                subject = subj_tpl.format(**fmt_args)
                greeting = GREETINGS[lang][rep % len(GREETINGS[lang])]
                body = f"{greeting}{body_tpl.format(**fmt_args)}"

                # Slight urgency variation for non-security tickets on later repeats so all levels appear naturally
                ticket_urgency = urgency
                if category != "security_incident" and rep >= 18 and urgency == "low":
                    ticket_urgency = "medium"

                tickets.append(
                    {
                        "id": f"SYN-{idx:04d}",
                        "customer_name": name,
                        "customer_email": email,
                        "subject": subject,
                        "body": body,
                        "language": lang,
                        "script": SCRIPT_MAP[lang],
                        "category": category,
                        "urgency": ticket_urgency,
                        "expected_queue": QUEUE_BY_CATEGORY[category],
                    }
                )
                idx += 1

    RNG.shuffle(tickets)
    return tickets


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    tickets = generate_tickets()

    jsonl_path = OUTPUT_DIR / "synthetic_tickets_600.jsonl"
    csv_path = OUTPUT_DIR / "synthetic_tickets_600.csv"

    with jsonl_path.open("w", encoding="utf-8") as f:
        for row in tickets:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    fieldnames = list(tickets[0].keys())
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(tickets)

    print(f"Generated {len(tickets)} tickets -> {jsonl_path.name} and {csv_path.name}")


if __name__ == "__main__":
    main()
