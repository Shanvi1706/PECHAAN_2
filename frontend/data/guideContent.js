/**
 * Full bilingual (English / Hindi) User Guide content.
 * Covers all pages, data lifecycle, export steps, and user troubleshooting.
 * Does NOT include backend/frontend technical troubleshooting.
 */
export const GUIDE_SECTIONS = [
  {
    id: 'overview',
    icon: '🧭',
    title: { en: 'Overview — How PEHCHAAN Works', hi: 'ओवरव्यू — PEHCHAAN कैसे काम करता है' },
    content: {
      en: `PEHCHAAN is a fully offline, camera-based face-recognition system for attendance and premises tracking. This section is a 60-second map of how everything fits together — read it first if you're new.

THE CORE FLOW, END TO END
1. REGISTER a person once (Register page) — enter their details and capture a few face photos. This creates their PEHCHAAN ID and stores a face embedding (a mathematical fingerprint of their face).
2. DETECT — every camera you add (Camera Controls page) continuously watches for faces. When a registered face is seen, it is matched against stored embeddings and logged automatically. There is no manual check-in/check-out button anywhere — the cameras are the only input.
3. Detections become ATTENDANCE — the Attendance Report page groups each person's detections for the day into sessions and works out PRESENT / LATE ARRIVAL / LATE (After 10 AM) / ABSENT / SHORT ATTENDANCE, plus any civilian fine, fully automatically (see the Attendance Report section for the exact rules and a worked example).
4. Detections also drive PREMISES — the Premises page shows who is inside the building right now, using the same camera Entry/Exit tagging (see the Premises and Camera Controls sections).
5. Everything is exportable — Data Log, Personnel Directory, and Attendance Report can each be downloaded as CSV / Excel / PDF at any time, and old data is auto-archived by Data Retention so the database never grows without limit.

PAGES AT A GLANCE
• Live Feed — watch cameras in real time; register unknown faces on the spot.
• Data Log — full detection history, with filters and export.
• Register — add a new person (Military or Civilian).
• Personnel Directory — manage everyone already registered (edit, transfer, archive, add more photos).
• Archived Personnel — retired / transferred-out people; record kept, hidden from active reports.
• Attendance Report — daily status and fines, per person, per day.
• Premises — who is inside right now, and for how long.
• Camera Controls — add / remove / start / stop cameras, and tag each Entry / Exit / Both.
• Video Analyze — run face recognition over an uploaded recording instead of a live camera.
• System Settings (Superadmin only) — recognition sensitivity, GPU/CPU mode, attendance rules, data retention.
• Data Retention & Archives — how long logs are kept and how old data is archived.
• Personnel Hierarchy & Ranks/Arms Reference — every field, rank, and abbreviation the Register form uses.
• Troubleshooting — fixes for common in-app problems (recognition, camera, exports).
• Installer & Camera Setup — fixes for the desktop app itself (install/launch problems) and for connecting RTSP/USB cameras.

WHO CAN DO WHAT
• Operator — Live Feed, Data Log, Register, Personnel Directory, Premises, Video Analyze.
• Admin — everything an Operator can, plus whichever extra pages a Superadmin has enabled for Admins (System Settings → Admin Features).
• Superadmin (the built-in "cyberjoar" account) — everything, including System Settings, Data Retention, and deciding what Admins can see.

The system works 100% offline — no internet connection is needed once installed, and no data ever leaves the computer it runs on.`,
      hi: `PEHCHAAN एक पूरी तरह ऑफ़लाइन, कैमरा-आधारित चेहरा-पहचान प्रणाली है, जो उपस्थिति (attendance) और परिसर (premises) ट्रैकिंग के लिए बनी है। यह अनुभाग बताता है कि पूरा सिस्टम एक साथ कैसे काम करता है — नए उपयोगकर्ता इसे सबसे पहले पढ़ें।

पूरी प्रक्रिया, शुरू से अंत तक
1. REGISTER — किसी व्यक्ति को एक बार पंजीकृत करें (Register पेज) — उसका विवरण भरें और कुछ चेहरे की फ़ोटो लें। इससे उसकी PEHCHAAN ID बनती है और चेहरे का embedding (गणितीय फिंगरप्रिंट) सुरक्षित होता है।
2. DETECT — आपके द्वारा जोड़ा गया हर कैमरा (Camera Controls पेज) लगातार चेहरों को देखता रहता है। जब कोई पंजीकृत चेहरा दिखता है, तो उसे संग्रहीत embeddings से मिलाया जाता है और स्वतः लॉग किया जाता है। कहीं भी manual check-in/check-out बटन नहीं है — कैमरे ही एकमात्र इनपुट हैं।
3. डिटेक्शन से ATTENDANCE बनती है — Attendance Report पेज हर व्यक्ति के दिन-भर के डिटेक्शन को सेशन में समूहित करता है और स्वतः PRESENT / LATE ARRIVAL / LATE (After 10 AM) / ABSENT / SHORT ATTENDANCE तय करता है, साथ ही सिविलियन फाइन भी (पूरा नियम और उदाहरण Attendance Report अनुभाग में देखें)।
4. डिटेक्शन से PREMISES भी चलता है — Premises पेज दिखाता है कि अभी परिसर में कौन है, उसी कैमरा Entry/Exit टैगिंग का उपयोग करके (देखें Premises और Camera Controls अनुभाग)।
5. सब कुछ निर्यात योग्य है — Data Log, Personnel Directory, और Attendance Report — तीनों को कभी भी CSV / Excel / PDF में डाउनलोड किया जा सकता है, और पुराना डेटा Data Retention द्वारा स्वतः आर्काइव होता रहता है ताकि डेटाबेस असीमित न बढ़े।

पेज एक नज़र में
• Live Feed — कैमरे रीयल-टाइम में देखें; अज्ञात चेहरों को वहीं पंजीकृत करें।
• Data Log — पूरा डिटेक्शन इतिहास, फ़िल्टर और निर्यात के साथ।
• Register — नया व्यक्ति जोड़ें (Military या Civilian)।
• Personnel Directory — पंजीकृत सभी व्यक्तियों को प्रबंधित करें (edit, transfer, archive, फ़ोटो जोड़ें)।
• Archived Personnel — सेवानिवृत्त/स्थानांतरित व्यक्ति; रिकॉर्ड रहता है, सक्रिय रिपोर्ट से छुपा रहता है।
• Attendance Report — हर व्यक्ति की रोज़ की स्थिति और फाइन।
• Premises — अभी परिसर में कौन है, और कितनी देर से।
• Camera Controls — कैमरे जोड़ें/हटाएं/शुरू/बंद करें, और हर एक को Entry / Exit / Both टैग करें।
• Video Analyze — लाइव कैमरे की जगह अपलोड की गई रिकॉर्डिंग पर चेहरा पहचान चलाएं।
• System Settings (केवल Superadmin) — पहचान संवेदनशीलता, GPU/CPU मोड, उपस्थिति नियम, डेटा प्रतिधारण।
• Data Retention & Archives — लॉग कितने दिन रखे जाते हैं और पुराना डेटा कैसे आर्काइव होता है।
• Personnel Hierarchy & Ranks/Arms Reference — Register फॉर्म के हर फ़ील्ड, रैंक और संक्षेपाक्षर का संदर्भ।
• Troubleshooting — सामान्य इन-ऐप समस्याओं (पहचान, कैमरा, निर्यात) के समाधान।
• Installer & Camera Setup — डेस्कटॉप ऐप (इंस्टॉल/लॉन्च समस्या) और RTSP/USB कैमरा जोड़ने से जुड़े समाधान।

कौन क्या कर सकता है
• Operator — Live Feed, Data Log, Register, Personnel Directory, Premises, Video Analyze।
• Admin — Operator के सभी अधिकार, साथ ही जो भी अतिरिक्त पेज Superadmin ने Admin के लिए सक्षम किए हों (System Settings → Admin Features)।
• Superadmin (built-in "cyberjoar" खाता) — सब कुछ, जिसमें System Settings, Data Retention, और यह तय करना कि Admin क्या देख सकते हैं, शामिल है।

सिस्टम 100% ऑफ़लाइन काम करता है — इंस्टॉल होने के बाद इंटरनेट की ज़रूरत नहीं, और कोई डेटा कभी भी इस कंप्यूटर से बाहर नहीं जाता।`,
    },
  },
  {
    id: 'live',
    icon: '📹',
    title: { en: 'Live Feed', hi: 'लाइव फीड' },
    content: {
      en: `The Live Feed page shows real-time video from all active cameras. Detected faces are automatically identified and shown with coloured boxes:

• Green box — Person is KNOWN (recognised with high confidence)
• Amber box — UNCERTAIN (match found but confidence is below threshold)
• Red box — UNKNOWN (no matching person in the database)
• Orange box (ARCHIVED) — A recognised person who has been archived. They are still detected and logged, but flagged so an operator notices them.

Numbered unknown faces:
• Every unidentified face is labelled directly on the video box as "#1 UNKNOWN", "#2 UNKNOWN", etc. — not just a plain "UNKNOWN" — so you can tell multiple unknown visitors apart on the same feed at a glance.
• The same number is shown next to that person's thumbnail in the "Live Now" side panel, so you can match a number on the video to its face crop before clicking "+ Register".
• Numbering is per-camera and resets whenever that camera is stopped and restarted — it is a temporary tag to tell people apart right now, not a permanent ID.

Single vs Grid view:
• Use the grid/single toggle to switch between one large feed and a multi-camera grid (4 tiles per page).
• The grid order follows the camera sequence set in the Cameras page (you can reorder them there).

How to use:
1. Open the Live Feed page — the camera starts automatically.
2. Registered persons are identified with their name and similarity score.
3. Click any face card to open a detailed snapshot (photo + confidence + camera info).
4. For an unknown person, click "+ Register". Choose Military or Civilian and enter the person's number (Regimental / Personal No.):
   • If that number is already registered (details entered but no photo yet), the captured face is LINKED to that record — completing it.
   • If the number is new, a record is created with the face, and you fill in the remaining details later from the Personnel directory.`,
      hi: `लाइव फीड पेज सभी सक्रिय कैमरों से रीयल-टाइम वीडियो दिखाता है। पहचाने गए चेहरों को रंगीन बॉक्स के साथ दिखाया जाता है:

• हरा बॉक्स — व्यक्ति KNOWN है (उच्च विश्वास के साथ पहचाना गया)
• एम्बर बॉक्स — UNCERTAIN (मिलान मिला लेकिन विश्वास थ्रेशोल्ड से नीचे)
• लाल बॉक्स — UNKNOWN (डेटाबेस में कोई मिलान नहीं)
• नारंगी बॉक्स (ARCHIVED) — एक पहचाना गया व्यक्ति जिसे आर्काइव किया गया है। उन्हें अभी भी पहचाना और लॉग किया जाता है, लेकिन ऑपरेटर को सचेत करने के लिए चिह्नित किया जाता है।

अज्ञात चेहरों की नंबरिंग:
• हर अज्ञात चेहरे को अब वीडियो बॉक्स पर सीधे "#1 UNKNOWN", "#2 UNKNOWN" जैसे नंबर के साथ दिखाया जाता है — सिर्फ़ "UNKNOWN" नहीं — ताकि एक ही फ़ीड पर कई अज्ञात व्यक्तियों को आसानी से अलग पहचाना जा सके।
• वही नंबर "Live Now" साइड पैनल में उस व्यक्ति के thumbnail के बगल में भी दिखता है, ताकि "+ Register" दबाने से पहले आप वीडियो पर दिखे नंबर को उसके face crop से मिला सकें।
• नंबरिंग प्रति-कैमरा होती है और कैमरा बंद/फिर से शुरू करने पर रीसेट हो जाती है — यह कोई स्थायी ID नहीं है, बस अभी के लिए लोगों को अलग पहचानने का एक अस्थायी टैग है।

सिंगल बनाम ग्रिड व्यू:
• एक बड़े फ़ीड और मल्टी-कैमरा ग्रिड (प्रति पेज 4 टाइल) के बीच स्विच करने के लिए grid/single टॉगल का उपयोग करें।
• ग्रिड क्रम Cameras पेज में सेट किए गए कैमरा अनुक्रम का अनुसरण करता है।

उपयोग कैसे करें:
1. लाइव फीड पेज खोलें — कैमरा स्वचालित रूप से शुरू होता है।
2. पंजीकृत व्यक्तियों को उनके नाम और समानता स्कोर के साथ पहचाना जाएगा।
3. विस्तृत स्नैपशॉट खोलने के लिए किसी भी चेहरे के कार्ड पर क्लिक करें।
4. अज्ञात व्यक्ति के लिए "+ Register" दबाएं। Military या Civilian चुनें और व्यक्ति का नंबर (Regimental / Personal No.) दर्ज करें:
   • यदि वह नंबर पहले से पंजीकृत है (विवरण दर्ज लेकिन अभी तक फ़ोटो नहीं), तो कैप्चर किया गया चेहरा उस रिकॉर्ड से LINK हो जाता है।
   • यदि नंबर नया है, तो चेहरे के साथ एक रिकॉर्ड बनता है, और शेष विवरण आप बाद में Personnel directory से भरते हैं।`,
    },
  },
  {
    id: 'datalog',
    icon: '📋',
    title: { en: 'Data Log', hi: 'डेटा लॉग' },
    content: {
      en: `The Data Log page shows the full history of every face detection event recorded by the system.

What each column means:
• Person — Name of recognised person ("UNKNOWN" if not matched)
• Status — Known / Uncertain / Unknown
• Camera — Which camera captured the detection
• Date & Time — When the detection happened
• Confidence — Similarity score (higher = more certain)
• Event — "Entry" (first detection after 5+ minute gap) or "Detection" (routine)

How to filter:
1. Set the From and To dates to narrow the time range.
2. Pick a specific person from the "Person" dropdown.
3. Choose a status (Known / Uncertain / Unknown).
4. Choose a camera.
5. Filter by personnel category: pick Type (Military / Civilian) — this reveals Category and Arm/Service (military) or Group (civilian). For example: Military → Officer → EME.
6. Click "▶ Apply" to run the filter. Click "Reset" to clear all filters (shows last 7 days by default).

Note: category filters (Type / Category / Arm / Group) only match known registered persons, since unknown faces have no category.

How to export data (honours all active filters):
1. Apply your filters to show exactly the records you want.
2. Click "⬇ CSV", "⬇ Excel", or "⬇ PDF" to download that filtered slice.
3. The export includes the PEHCHAAN ID, person, type, role/department, status, confidence, camera, date/time and event.`,
      hi: `डेटा लॉग पेज सिस्टम द्वारा दर्ज की गई हर चेहरा पहचान घटना का पूरा इतिहास दिखाता है।

प्रत्येक कॉलम का अर्थ:
• Person — पहचाने गए व्यक्ति का नाम ("UNKNOWN" अगर मिलान नहीं)
• Status — Known / Uncertain / Unknown
• Camera — किस कैमरे ने पहचान की
• Date & Time — पहचान कब हुई
• Confidence — समानता स्कोर (अधिक = अधिक निश्चित)
• Event — "Entry" (5+ मिनट के अंतराल के बाद पहली पहचान) या "Detection" (नियमित)

फ़िल्टर कैसे करें:
1. समय सीमा कम करने के लिए From और To तारीखें सेट करें।
2. "Person" ड्रॉपडाउन से किसी विशिष्ट व्यक्ति को चुनें।
3. स्थिति चुनें (Known / Uncertain / Unknown)।
4. कैमरा चुनें।
5. श्रेणी के अनुसार फ़िल्टर करें: Type (Military / Civilian) चुनें — इससे Category और Arm/Service (military) या Group (civilian) दिखते हैं। उदाहरण: Military → Officer → EME।
6. फ़िल्टर चलाने के लिए "▶ Apply" पर क्लिक करें। साफ़ करने के लिए "Reset"।

नोट: श्रेणी फ़िल्टर केवल ज्ञात पंजीकृत व्यक्तियों से मेल खाते हैं, क्योंकि अज्ञात चेहरों की कोई श्रेणी नहीं होती।

डेटा निर्यात कैसे करें (सभी सक्रिय फ़िल्टर लागू होते हैं):
1. इच्छित रिकॉर्ड दिखाने के लिए फ़िल्टर लागू करें।
2. उस फ़िल्टर किए गए डेटा को डाउनलोड करने के लिए "⬇ CSV", "⬇ Excel", या "⬇ PDF" पर क्लिक करें।
3. निर्यात में PEHCHAAN ID, व्यक्ति, प्रकार, भूमिका/विभाग, स्थिति, विश्वास, कैमरा, दिनांक/समय और घटना शामिल हैं।`,
    },
  },
  {
    id: 'register',
    icon: '👤',
    title: { en: 'Register Person', hi: 'व्यक्ति पंजीकरण' },
    content: {
      en: `The Register page adds new personnel in two tracks — Military and Civilian.

Step-by-step:
1. SELECT TYPE — Choose Military or Civilian.
2. ENTER DETAILS —
   • Military: Full Name, Regimental Number, Category (Officer / JCO / OR) → Rank, Arm/Service, Unit, Appointment. (Optional: service number, dates.)
   • Civilian: Full Name, Personal Number, Group (HQ / WM / PM), Class (NIP / IP), Trade, Section.
   As you type, a preview of the person's unique PEHCHAAN ID is shown.
3. FACE PHOTOS (optional) — Upload photos, capture from the webcam, or upload a short 360° video. You may also click "Skip & Save" to register the details now and add the face later.
4. DONE — The success screen shows the assigned PEHCHAAN ID and status.

About the PEHCHAAN ID:
• Every person gets a unique, searchable role-path ID, e.g. PEH/EME/509-ABW/OFFR/0042 (military),
  PEH/HQ/IP/WELDER/0007 (civilian, Trade), or PEH/HQ/NIP/CLERK/0008 (civilian, Designation).
• You can later search any segment (EME, OFFR, HQ, a unit, or the full ID) to find people.

Registration status:
• Complete — details + at least one face photo.
• Photo pending — details saved, no face yet (add it later from the directory or live at the gate).
• Details pending — face captured live by number, details still to be filled in.

Duplicate check: a Regimental / Personal Number that already exists is blocked, so the same person is never registered twice.`,
      hi: `रजिस्टर पेज दो ट्रैक में नए कर्मियों को जोड़ता है — Military और Civilian।

चरण-दर-चरण:
1. TYPE चुनें — Military या Civilian चुनें।
2. विवरण दर्ज करें —
   • Military: पूरा नाम, Regimental Number, Category (Officer / JCO / OR) → Rank, Arm/Service, Unit, Appointment। (वैकल्पिक: service number, तिथियाँ।)
   • Civilian: पूरा नाम, Personal Number, Group (HQ / WM / PM), Class (NIP / IP), Trade, Section।
   टाइप करते समय व्यक्ति की अद्वितीय PEHCHAAN ID का पूर्वावलोकन दिखता है।
3. फ़ोटो (वैकल्पिक) — फ़ोटो अपलोड करें, वेबकैम से कैप्चर करें, या छोटा 360° वीडियो अपलोड करें। आप "Skip & Save" दबाकर अभी विवरण सहेज सकते हैं और चेहरा बाद में जोड़ सकते हैं।
4. पूर्ण — सफलता स्क्रीन असाइन की गई PEHCHAAN ID और स्थिति दिखाती है।

PEHCHAAN ID के बारे में:
• हर व्यक्ति को एक अद्वितीय, खोजने योग्य role-path ID मिलती है, जैसे PEH/EME/509-ABW/OFFR/0042 (military),
  PEH/HQ/IP/WELDER/0007 (civilian, Trade), या PEH/HQ/NIP/CLERK/0008 (civilian, Designation)।
• आप बाद में किसी भी खंड (EME, OFFR, HQ, यूनिट, या पूरी ID) से व्यक्तियों को खोज सकते हैं।

पंजीकरण स्थिति:
• Complete — विवरण + कम से कम एक चेहरा फ़ोटो।
• Photo pending — विवरण सहेजे, अभी चेहरा नहीं।
• Details pending — नंबर से लाइव चेहरा कैप्चर, विवरण भरना बाकी।

डुप्लिकेट जाँच: पहले से मौजूद Regimental / Personal Number ब्लॉक किया जाता है, इसलिए एक ही व्यक्ति दो बार पंजीकृत नहीं होता।`,
    },
  },
  {
    id: 'persons',
    icon: '👥',
    title: { en: 'Personnel Directory', hi: 'कार्मिक निर्देशिका' },
    content: {
      en: `The Personnel directory lists all active personnel with their PEHCHAAN ID, rank/class, department and registration status.

Search & filter:
• Search by PEHCHAAN ID, name, or number.
• Filter by Type (Military / Civilian), then Category / Arm / Rank / Unit (military) or Group (civilian).

What you can do on each card:
• + Photos — Add more face samples for better recognition.
• Complete — (shown for "Details pending" records) fill in the remaining details of someone whose face was captured live.
• Edit — Update any field, including Rank (a promotion). Every change is recorded in the person's history.
• Transfer — Move the person to a new Unit / Arm / Section. The old and new values are logged and the PEHCHAAN ID is regenerated.
• Log — See all detections for that person.
• Archive — Move the person to the Archived list (see the Archived section). Their face data is kept.

Export / Report:
• Click "⤓ Export / Report", choose how to group the data (by arm, unit, rank, group, etc.) and download as CSV, Excel, or PDF. The current filters are applied.

Status badges:
• Complete — details + a face photo (recognition active).
• Photo pending — details only; add a face to enable recognition.
• Details pending — face captured live; complete the details.`,
      hi: `कार्मिक निर्देशिका सभी सक्रिय कर्मियों को उनकी PEHCHAAN ID, rank/class, विभाग और पंजीकरण स्थिति के साथ सूचीबद्ध करती है।

खोज और फ़िल्टर:
• PEHCHAAN ID, नाम, या नंबर से खोजें।
• Type (Military / Civilian) से फ़िल्टर करें, फिर Category / Arm / Rank / Unit (military) या Group (civilian)।

प्रत्येक कार्ड पर आप क्या कर सकते हैं:
• + Photos — बेहतर पहचान के लिए अधिक चेहरे के नमूने जोड़ें।
• Complete — ("Details pending" रिकॉर्ड के लिए) उस व्यक्ति का शेष विवरण भरें जिसका चेहरा लाइव कैप्चर हुआ था।
• Edit — कोई भी फ़ील्ड अपडेट करें, जैसे Rank (पदोन्नति)। हर बदलाव इतिहास में दर्ज होता है।
• Transfer — व्यक्ति को नई Unit / Arm / Section में ले जाएँ। पुराने और नए मान लॉग होते हैं और PEHCHAAN ID पुनः बनती है।
• Log — उस व्यक्ति की सभी पहचान देखें।
• Archive — व्यक्ति को Archived सूची में ले जाएँ (Archived अनुभाग देखें)। उनका चेहरा डेटा रखा जाता है।

निर्यात / रिपोर्ट:
• "⤓ Export / Report" पर क्लिक करें, डेटा को समूहित करने का तरीका चुनें (arm, unit, rank, group आदि) और CSV, Excel, या PDF के रूप में डाउनलोड करें। वर्तमान फ़िल्टर लागू होते हैं।

स्थिति बैज:
• Complete — विवरण + चेहरा फ़ोटो (पहचान सक्रिय)।
• Photo pending — केवल विवरण; पहचान सक्षम करने के लिए चेहरा जोड़ें।
• Details pending — लाइव चेहरा कैप्चर; विवरण पूरा करें।`,
    },
  },
  {
    id: 'archived',
    icon: '🗄️',
    title: { en: 'Archived Personnel', hi: 'आर्काइव किए गए कर्मी' },
    content: {
      en: `The Archived page holds personnel who have been retired, transferred out, or otherwise set aside — without losing their face data.

Key behaviour:
• Archiving does NOT delete the person. Their face embeddings are kept.
• An archived person is STILL recognised on camera, but is drawn with an ORANGE box labelled "ARCHIVED" so an operator notices them.
• Archived personnel are excluded from active attendance reports.

What you can do here:
• Restore — Return the person to the active Personnel directory.
• Delete permanently — Remove the record, all face embeddings, and detection logs. This cannot be undone.
• Search archived personnel by name, ID, or number.

When to use Archive vs Delete:
• Use Archive for retirement / posting out / temporarily inactive personnel — you keep the record and recognition.
• Use Delete only when the record must be erased completely.`,
      hi: `Archived पेज उन कर्मियों को रखता है जो सेवानिवृत्त, स्थानांतरित, या अलग रखे गए हैं — उनके चेहरे का डेटा खोए बिना।

मुख्य व्यवहार:
• आर्काइव करने से व्यक्ति हटता नहीं है। उनके face embeddings रखे जाते हैं।
• आर्काइव किया गया व्यक्ति कैमरे पर अब भी पहचाना जाता है, लेकिन उसे "ARCHIVED" लेबल वाले नारंगी बॉक्स से दिखाया जाता है ताकि ऑपरेटर ध्यान दे।
• आर्काइव किए गए कर्मी सक्रिय उपस्थिति रिपोर्ट से बाहर रखे जाते हैं।

यहाँ आप क्या कर सकते हैं:
• Restore — व्यक्ति को सक्रिय कार्मिक निर्देशिका में वापस लाएँ।
• Delete permanently — रिकॉर्ड, सभी face embeddings और पहचान लॉग हटाएँ। यह पूर्ववत नहीं किया जा सकता।
• नाम, ID, या नंबर से आर्काइव किए गए कर्मियों को खोजें।

Archive बनाम Delete कब उपयोग करें:
• सेवानिवृत्ति / पोस्टिंग आउट / अस्थायी रूप से निष्क्रिय कर्मियों के लिए Archive का उपयोग करें।
• केवल तब Delete का उपयोग करें जब रिकॉर्ड पूरी तरह मिटाना हो।`,
    },
  },
  {
    id: 'attendance',
    icon: '📅',
    title: { en: 'Attendance Report', hi: 'उपस्थिति रिपोर्ट' },
    content: {
      en: `The Attendance Report calculates daily attendance status for every employee from face-recognition detection logs — using each camera's configured direction (Entry / Exit / Both, see the Cameras section) to reconstruct real presence, not just raw timestamps.

STEP 1 — Sessions (grouping detections into presence blocks)
• All of a person's detections for a day are grouped into "sessions": a new session starts whenever the gap since the last detection exceeds the Break Gap (default 12 minutes).
• Two directional rules then adjust these raw sessions using each camera's Type:
  1. Transit merge — if a session ends with an EXIT-camera detection and the next session starts with an ENTRY-camera detection within the Transit Buffer (default 30 minutes), they are merged into one. The person was simply walking from the exit camera to the gate, not re-entering.
     Example: seen on the exit camera at 2:00 PM, then at the gate at 2:20 PM (20 ≤ 30 min) → one continuous exit, not a new visit.
  2. Gap-presence rule — if a session has NO exit-camera detection in it at all, the gap to the next session is NOT treated as a break. The person is assumed to have stayed on the premises the whole time, since there is no evidence they left.
     Example: seen at the gate at 9:38 AM, not seen again until 3:55 PM, no exit-camera sighting in between → the whole 9:38 AM–3:55 PM span counts as one working session.
     This rule only applies once at least one camera in the system is set to "Exit" — with no exit camera configured, gaps still behave as plain breaks (the older, conservative behaviour).

STEP 2 — Late arrival & civilian fine
• Grace Period (default 15 min) — arriving within this many minutes of the shift start is never late.
• After the grace period, a civilian is fined per 15-minute block: ₹50 for the first block, another ₹50 for each further block, capped at 4 blocks — ₹200 is the maximum possible fine for one day, however much later the person actually arrives:
     09:15 → ₹50    09:30 → +₹50 (₹100)    09:45 → +₹50 (₹150)    10:00 → +₹50 (₹200, capped)
• Military personnel are never fined — their lateness is still shown, just with ₹0 deduction.
• Late Cutoff (default 60 minutes after shift start, i.e. 10:00 for a 09:00 shift) — arriving after this time additionally marks the day LATE (After 10 AM) and highlights the whole row RED in every report (CSV / Excel / PDF and the on-screen table), with a "Came after 10 AM" note.
• Grace Period, Late Cutoff, Entry Start Time, and the Civilian Late Deduction amount are all adjustable from System Settings → Attendance (Superadmin only).

STEP 3 — Status (what gets shown)
• ✓ PRESENT — a real session was recorded (2 or more detections) and the person was on time.
• ⏰ LATE ARRIVAL — real session, late (past grace) but before the cutoff time. Fine applies but the row is not highlighted red.
• 🔴 LATE (After 10 AM) — real session, arrived after the cutoff. RED row, fine capped at ₹200. The person is still marked PRESENT, just flagged and fined for lateness — a late arrival is never turned into "Half Day" or "Short Attendance" merely because the day's total hours look small.
• ↓ SHORT ATTENDANCE — only a single, isolated detection all day (no second sighting to confirm a real session) — not enough evidence to count as a full attendance day; shown for manual review.
• ✕ ABSENT — zero detections for that day.

Viewing attendance:
1. Open Attendance Report.
2. Select a date (or a date range) and the expected shift hours.
3. The page shows every employee with their status, entry/exit time (12-hour format, e.g. 5:06 PM), working/break time, attendance %, sessions, and — if any — that day's Fine amount.
4. Click any employee row to see their full timeline, session-by-session breakdown, and fine details in a popup.

How to export attendance:
1. Select the date range and filters you want.
2. Click "CSV", "Excel", or "PDF" to download.
3. Every export includes a dedicated Fine (₹) column — not just buried inside the notes text — with all times in 12-hour AM/PM format and all dates as dd-mm-yyyy. Civilian rows for arrivals after the cutoff are shown in red in the PDF.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
FULL WORKED EXAMPLE — CIVILIAN "RAMESH" (shift 09:00, Grace 15 min, Cutoff 60 min, Break Gap 12 min)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Cameras: Gate-1/Gate-2/Gate-3 = Entry, Corridor-1 = Exit.

Detections through the day:
  09:32 AM  Gate-1 (Entry)      — first sighting today
  09:34 AM  Gate-1 (Entry)      — 2 min later, same session
  01:05 PM  Corridor-1 (Exit)   — 3h31m gap since 09:34 → new session, but this one ends on an EXIT camera
  01:40 PM  Gate-2 (Entry)      — 35 min after the exit sighting
  05:50 PM  Corridor-1 (Exit)   — new session (4h10m gap, no exit evidence in between → see rule below)

How this is worked out, step by step:
1. Sessions — grouped by the 12-minute Break Gap: {09:32, 09:34} is session A. {01:05 PM} is session B (ends on Exit). {01:40 PM} is session C. {05:50 PM} is session D.
2. Transit merge — session B ends on Corridor-1 (Exit) and session C starts on Gate-2 (Entry) only 35 minutes later — that's OVER the 30-minute Transit Buffer, so this does NOT merge; it is treated as a genuine exit-and-return (a lunch break).
3. Gap-presence rule — session C → session D has a 4h10m gap with no exit-camera detection inside session C, so that gap is NOT a break — Ramesh is assumed to have stayed inside the whole afternoon. Session C and D are effectively one continuous afternoon presence for working-time purposes.
4. Entry time = 09:32 AM. Arrived 32 minutes after the 09:00 shift start — that is past the 15-minute Grace Period, so this is a LATE arrival, but it is before the 60-minute Late Cutoff (10:00 AM), so the day is NOT flagged red — status is "⏰ LATE ARRIVAL", not "🔴 LATE (After 10 AM)".
5. Civilian fine — 32 minutes late = 3 full 15-minute blocks past grace (15–30 = block 1, 30–45 = block 2 covers the 32-min mark... using the block table from Step 2 above): 09:15→₹50, 09:30→₹100. Since Ramesh arrived at 09:32 (just past the 09:30 mark), his fine is ₹100.
6. Exit time = 05:50 PM (last detection of the day, on the Exit camera — confirms he actually left).
7. Final row: Status "⏰ LATE ARRIVAL", Entry 9:32 AM, Exit 5:50 PM, Working ≈ 7h48m minus the lunch break, Sessions 4, Fine ₹100, Note: "Late by 32m; Fine: ₹100 (2×15 min)".

Same scenario but Ramesh is MILITARY instead of civilian: everything above is identical except step 5 — the fine is always ₹0 for military personnel, though the LATE ARRIVAL status and the 32-minute lateness are still shown for the record.

If Ramesh had shown up at 10:05 AM instead of 09:32 AM: that is past the 60-minute Late Cutoff, so the status becomes "🔴 LATE (After 10 AM)", the whole row is highlighted red in every report, the note reads "Came after 10 AM", and — being over 45 minutes late — the fine is capped at the maximum ₹200 (4 blocks), regardless of exactly how much later than 10:00 he arrived.

If Corridor-1 had NOT been configured as an Exit camera at all (i.e. every camera left on "Both"): none of the directional rules above would apply — the system would fall back to treating every gap over 12 minutes as a plain break, and the 09:34 AM → 01:05 PM gap (over 3 hours) would show as a long break in the working-time total instead of being correctly understood as "left the building, came back."`,
      hi: `उपस्थिति रिपोर्ट, चेहरा पहचान लॉग से हर कर्मचारी की दैनिक उपस्थिति स्थिति की गणना करती है — इसके लिए हर कैमरे की दिशा (Entry / Exit / Both, देखें Cameras अनुभाग) का उपयोग करके असली उपस्थिति पुनर्निर्मित की जाती है, सिर्फ़ कच्चे टाइमस्टैम्प से नहीं।

चरण 1 — सेशन (डिटेक्शन को उपस्थिति ब्लॉक में समूहित करना)
• किसी व्यक्ति के एक दिन के सभी डिटेक्शन को "सेशन" में समूहित किया जाता है: जब भी पिछले डिटेक्शन के बाद का अंतराल Break Gap (डिफ़ॉल्ट 12 मिनट) से ज़्यादा हो, नया सेशन शुरू होता है।
• फिर दो दिशा-आधारित नियम इन सेशनों को कैमरे के Type के अनुसार समायोजित करते हैं:
  1. Transit merge — अगर कोई सेशन EXIT-कैमरा डिटेक्शन पर खत्म होता है और अगला सेशन Transit Buffer (डिफ़ॉल्ट 30 मिनट) के अंदर ENTRY-कैमरा डिटेक्शन से शुरू होता है, तो दोनों को एक मान लिया जाता है। व्यक्ति सिर्फ़ exit कैमरे से गेट तक चल रहा था, वापस अंदर नहीं आया।
     उदाहरण: 2:00 PM पर exit कैमरे पर दिखा, फिर 2:20 PM पर गेट पर (20 ≤ 30 मिनट) → एक ही निरंतर exit, नई विज़िट नहीं।
  2. Gap-presence नियम — अगर किसी सेशन में बिल्कुल भी EXIT-कैमरा डिटेक्शन नहीं है, तो अगले सेशन तक का गैप "ब्रेक" नहीं माना जाता। सिस्टम मान लेता है कि व्यक्ति पूरे समय परिसर में ही था, क्योंकि उसके बाहर जाने का कोई सबूत नहीं है।
     उदाहरण: सुबह 9:38 बजे गेट पर दिखा, फिर दोपहर 3:55 बजे तक दोबारा नहीं दिखा, बीच में कोई exit-कैमरा डिटेक्शन नहीं → पूरा 9:38 AM–3:55 PM स्पैन एक कार्य-सेशन के रूप में गिना जाता है।
     यह नियम तभी लागू होता है जब सिस्टम में कम से कम एक कैमरा "Exit" पर सेट हो — कोई exit कैमरा कॉन्फ़िगर न होने पर, गैप पहले जैसा सामान्य ब्रेक ही माना जाता है।

चरण 2 — लेट एंट्री और सिविलियन फाइन
• Grace Period (डिफ़ॉल्ट 15 मिनट) — शिफ्ट शुरू होने के इतने मिनट के अंदर आना कभी लेट नहीं माना जाता।
• Grace Period के बाद, सिविलियन को हर 15-मिनट ब्लॉक पर फाइन लगता है: पहले ब्लॉक पर ₹50, हर अगले ब्लॉक पर +₹50, अधिकतम 4 ब्लॉक तक — यानी एक दिन में अधिकतम ₹200 फाइन, चाहे व्यक्ति कितना भी देर से क्यों न आए:
     09:15 → ₹50    09:30 → +₹50 (₹100)    09:45 → +₹50 (₹150)    10:00 → +₹50 (₹200, अधिकतम)
• Military कर्मियों पर कभी फाइन नहीं लगता — उनकी देरी फिर भी दिखेगी, बस कटौती ₹0 रहेगी।
• Late Cutoff (डिफ़ॉल्ट शिफ्ट शुरू होने के 60 मिनट बाद, यानी 09:00 शिफ्ट के लिए 10:00) — इसके बाद आने पर दिन को LATE (After 10 AM) भी माना जाता है और हर रिपोर्ट (CSV / Excel / PDF और स्क्रीन पर टेबल) में पूरी पंक्ति RED दिखती है, साथ में "Came after 10 AM" नोट।
• Grace Period, Late Cutoff, Entry Start Time, और Civilian Late Deduction राशि — ये सभी System Settings → Attendance (केवल Superadmin) से बदले जा सकते हैं।

चरण 3 — स्टेटस (क्या दिखता है)
• ✓ PRESENT — असली सेशन दर्ज हुआ (2 या अधिक डिटेक्शन) और व्यक्ति समय पर आया।
• ⏰ LATE ARRIVAL — असली सेशन, लेट (grace के बाद) लेकिन cutoff से पहले। फाइन लगेगा लेकिन पंक्ति RED नहीं होगी।
• 🔴 LATE (After 10 AM) — असली सेशन, cutoff के बाद आया। RED पंक्ति, फाइन अधिकतम ₹200। व्यक्ति फिर भी PRESENT ही माना जाता है, बस लेट होने के लिए फ्लैग और फाइन होता है — सिर्फ़ इसलिए कि दिन के कुल घंटे कम दिखे, इसे कभी "Half Day" या "Short Attendance" में नहीं बदला जाता।
• ↓ SHORT ATTENDANCE — पूरे दिन में सिर्फ़ एक ही अकेला डिटेक्शन (असली सेशन की पुष्टि के लिए दूसरी बार नहीं दिखा) — पूरे दिन की उपस्थिति मानने के लिए पर्याप्त सबूत नहीं; मैनुअल जाँच के लिए दिखाया जाता है।
• ✕ ABSENT — उस दिन शून्य डिटेक्शन।

उपस्थिति देखना:
1. उपस्थिति रिपोर्ट खोलें।
2. तारीख (या तारीख रेंज) और अपेक्षित शिफ्ट घंटे चुनें।
3. पेज हर कर्मचारी को उसकी स्थिति, एंट्री/एग्ज़िट समय (12-घंटे फॉर्मेट, जैसे 5:06 PM), working/break समय, attendance %, सेशन, और — अगर हो तो — उस दिन की Fine राशि के साथ दिखाता है।
4. पूरी टाइमलाइन, सेशन-दर-सेशन विवरण और फाइन का विवरण देखने के लिए किसी भी कर्मचारी पंक्ति पर क्लिक करें।

उपस्थिति निर्यात कैसे करें:
1. इच्छित तारीख रेंज और फ़िल्टर चुनें।
2. डाउनलोड करने के लिए "CSV", "Excel", या "PDF" पर क्लिक करें।
3. हर एक्सपोर्ट में एक अलग Fine (₹) कॉलम होता है — सिर्फ़ notes टेक्स्ट में छिपा नहीं — सभी समय 12-घंटे AM/PM फॉर्मेट में और सभी तारीखें dd-mm-yyyy में। cutoff के बाद आने वाले सिविलियन की पंक्तियाँ PDF में लाल दिखती हैं।

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
पूरा उदाहरण — सिविलियन "रमेश" (शिफ्ट 09:00, Grace 15 मिनट, Cutoff 60 मिनट, Break Gap 12 मिनट)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
कैमरे: Gate-1/Gate-2/Gate-3 = Entry, Corridor-1 = Exit।

दिनभर के डिटेक्शन:
  09:32 AM  Gate-1 (Entry)      — आज की पहली दिखावट
  09:34 AM  Gate-1 (Entry)      — 2 मिनट बाद, वही सेशन
  01:05 PM  Corridor-1 (Exit)   — 09:34 के बाद 3घं31मि का गैप → नया सेशन, पर यह EXIT कैमरे पर खत्म होता है
  01:40 PM  Gate-2 (Entry)      — exit साइटिंग के 35 मिनट बाद
  05:50 PM  Corridor-1 (Exit)   — नया सेशन (4घं10मि गैप, बीच में कोई exit सबूत नहीं → नीचे नियम देखें)

चरण-दर-चरण गणना:
1. सेशन — 12-मिनट Break Gap से समूहित: {09:32, 09:34} सेशन A है। {01:05 PM} सेशन B (Exit पर खत्म)। {01:40 PM} सेशन C। {05:50 PM} सेशन D।
2. Transit merge — सेशन B, Corridor-1 (Exit) पर खत्म होता है और सेशन C सिर्फ़ 35 मिनट बाद Gate-2 (Entry) पर शुरू होता है — यह 30-मिनट Transit Buffer से ज़्यादा है, इसलिए मर्ज नहीं होता; इसे असली exit-and-return (लंच ब्रेक) माना जाता है।
3. Gap-presence नियम — सेशन C → सेशन D के बीच 4घं10मि का गैप है और सेशन C में कोई exit-कैमरा डिटेक्शन नहीं है, इसलिए यह गैप "ब्रेक" नहीं माना जाता — रमेश पूरी दोपहर अंदर ही रहा माना जाता है। काम के समय के हिसाब से सेशन C और D एक ही निरंतर उपस्थिति हैं।
4. Entry समय = 09:32 AM। 09:00 शिफ्ट शुरू होने के 32 मिनट बाद आया — यह 15-मिनट Grace Period से ज़्यादा है, इसलिए यह LATE arrival है, लेकिन 60-मिनट Late Cutoff (10:00 AM) से पहले है, इसलिए दिन RED फ्लैग नहीं होता — स्थिति "⏰ LATE ARRIVAL" है, "🔴 LATE (After 10 AM)" नहीं।
5. सिविलियन फाइन — grace के बाद 32 मिनट लेट = ऊपर STEP 2 वाली ब्लॉक टेबल के अनुसार: 09:15→₹50, 09:30→₹100। चूंकि रमेश 09:32 पर आया (09:30 के निशान से थोड़ा बाद), उसका फाइन ₹100 है।
6. Exit समय = 05:50 PM (दिन का आख़िरी डिटेक्शन, Exit कैमरे पर — पुष्टि करता है कि वह वाकई गया)।
7. अंतिम पंक्ति: स्थिति "⏰ LATE ARRIVAL", Entry 9:32 AM, Exit 5:50 PM, Working ≈ 7घं48मि माइनस लंच ब्रेक, Sessions 4, Fine ₹100, नोट: "Late by 32m; Fine: ₹100 (2×15 min)"।

वही स्थिति पर रमेश MILITARY हो, civilian नहीं: ऊपर सब कुछ same रहता है, सिर्फ़ चरण 5 बदलता है — military कर्मियों का फाइन हमेशा ₹0 रहता है, हालांकि LATE ARRIVAL स्थिति और 32 मिनट की देरी रिकॉर्ड में फिर भी दिखती है।

अगर रमेश 09:32 की जगह 10:05 AM पर आता: यह 60-मिनट Late Cutoff से बाद है, इसलिए स्थिति "🔴 LATE (After 10 AM)" बन जाती है, हर रिपोर्ट में पूरी पंक्ति RED हाइलाइट होती है, नोट में "Came after 10 AM" लिखा होता है, और — 45 मिनट से ज़्यादा लेट होने के कारण — फाइन अधिकतम ₹200 (4 ब्लॉक) पर capped हो जाता है, चाहे वह 10:00 के बाद ठीक कितनी देर से आया हो।

अगर Corridor-1 को बिल्कुल भी Exit कैमरा के रूप में कॉन्फ़िगर न किया गया होता (यानी हर कैमरा "Both" पर ही होता): ऊपर के कोई भी दिशा-आधारित नियम लागू नहीं होते — सिस्टम हर 12 मिनट से बड़े गैप को सामान्य ब्रेक मान लेता, और 09:34 AM → 01:05 PM का गैप (3 घंटे से ज़्यादा) working-time में एक लंबे ब्रेक के रूप में दिखता, न कि सही तरीके से "बाहर गया, वापस आया" के रूप में।`,
    },
  },
  {
    id: 'premises',
    icon: '🏢',
    title: { en: 'Premises', hi: 'परिसर' },
    content: {
      en: `The Premises page shows who is currently inside your premises in real time — using each camera's configured direction (Entry / Exit / Both) to tell "walking in" apart from "walking out", not just how recently someone was seen.

How occupancy is determined:
• If a person's most recent detection is on an EXIT-type camera, they are shown OUTSIDE immediately — being seen at the exit camera is treated as proof they are leaving.
• If their most recent detection is on an ENTRY or BOTH-type camera, they are shown INSIDE, as long as it happened within the configured presence timeout (default 5 minutes).
• Transit buffer exception: if a person is seen at the exit camera and then at an entry/gate camera shortly after — within the Transit Buffer (default 30 minutes) — they are still shown OUTSIDE. That gate sighting is treated as the tail end of the same exit, not a re-entry. Only a gate sighting AFTER the transit buffer window (or with no prior exit-camera sighting at all) counts as a genuine return to INSIDE.

Worked example (matches a typical layout — gate cameras set to Entry, one inside camera set to Exit):
  2:00 PM  seen on the Exit camera        → now OUTSIDE
  2:20 PM  seen on a gate (Entry) camera  → still OUTSIDE (20 ≤ 30 min transit buffer — still leaving)
  2:25 PM  seen on the Exit camera again  → still/again OUTSIDE
  5:00 PM  seen on a gate (Entry) camera  → now INSIDE (well past the transit buffer since any exit sighting — a genuine re-entry)

Colour coding on the timeline bar:
• Green segments = time spent inside (working)
• Grey segments = breaks (a genuine gap — either exit-camera evidence, or no directional camera involved)
• Red/empty = absent periods

Unknown visitors:
• Persons not in the database are counted as "Unidentified Visitors" and shown separately, each numbered (#1, #2, …) so you can tell multiple unknown visitors apart on the same feed.
• Register them via the Live Feed "+ Register" button to give them a name.

How to use:
1. Open the Premises page — it refreshes automatically every few seconds.
2. The counter at the top shows total persons currently inside.
3. Click any person to see their entry/exit timeline for today.`,
      hi: `Premises पेज बताता है कि अभी आपके परिसर में कौन है — इसके लिए हर कैमरे की दिशा (Entry / Exit / Both) का उपयोग करके "अंदर आना" और "बाहर जाना" अलग पहचाना जाता है, सिर्फ़ यह नहीं कि व्यक्ति कितनी देर पहले दिखा था।

अधिभोग (occupancy) कैसे तय होता है:
• अगर किसी व्यक्ति की सबसे हालिया पहचान किसी EXIT-टाइप कैमरे पर हुई है, तो उसे तुरंत OUTSIDE दिखाया जाता है — exit कैमरे पर दिखना ही उसके बाहर जाने का सबूत माना जाता है।
• अगर सबसे हालिया पहचान किसी ENTRY या BOTH-टाइप कैमरे पर हुई है, तो व्यक्ति INSIDE दिखता है, बशर्ते यह कॉन्फ़िगर किए गए presence timeout (डिफ़ॉल्ट 5 मिनट) के अंदर हो।
• Transit buffer अपवाद: अगर व्यक्ति exit कैमरे पर दिखा और उसके थोड़ी देर बाद — Transit Buffer (डिफ़ॉल्ट 30 मिनट) के अंदर — किसी entry/gate कैमरे पर भी दिख जाए, तो भी उसे OUTSIDE ही दिखाया जाता है। यह gate वाली साइटिंग उसी exit प्रक्रिया का अंतिम हिस्सा मानी जाती है, वापसी नहीं। सिर्फ़ transit buffer के बाद वाली gate साइटिंग (या बिना किसी पिछली exit-साइटिंग के) को असली वापसी (INSIDE) माना जाता है।

उदाहरण (सामान्य सेटअप — गेट कैमरे Entry पर, एक अंदर वाला कैमरा Exit पर सेट):
  2:00 PM  Exit कैमरे पर दिखा        → अब OUTSIDE
  2:20 PM  गेट (Entry) कैमरे पर दिखा  → अब भी OUTSIDE (20 ≤ 30 मिनट transit buffer — अभी भी बाहर जा रहा है)
  2:25 PM  फिर से Exit कैमरे पर दिखा  → अब भी/फिर से OUTSIDE
  5:00 PM  गेट (Entry) कैमरे पर दिखा  → अब INSIDE (किसी भी exit साइटिंग के बाद काफी लंबा गैप — असली वापसी)

टाइमलाइन बार पर रंग कोडिंग:
• हरे खंड = अंदर बिताया समय (काम)
• ग्रे खंड = ब्रेक (असली गैप — या तो exit-कैमरा सबूत के साथ, या कोई दिशा-आधारित कैमरा शामिल नहीं)
• लाल/खाली = अनुपस्थित अवधि

अज्ञात आगंतुक:
• डेटाबेस में नहीं आने वाले व्यक्तियों को "Unidentified Visitors" के रूप में अलग से गिना जाता है, हर एक को नंबर (#1, #2, …) दिया जाता है ताकि एक ही फ़ीड पर कई अज्ञात आगंतुक अलग पहचाने जा सकें।
• उन्हें नाम देने के लिए लाइव फीड "+ Register" बटन के माध्यम से पंजीकृत करें।

उपयोग कैसे करें:
1. Premises पेज खोलें — यह हर कुछ सेकंड में स्वचालित रूप से रीफ्रेश होता है।
2. शीर्ष पर काउंटर वर्तमान में अंदर कुल व्यक्तियों की संख्या दिखाता है।
3. आज की प्रवेश/निकास टाइमलाइन देखने के लिए किसी भी व्यक्ति पर क्लिक करें।`,
    },
  },
  {
    id: 'cameras',
    icon: '🎥',
    title: { en: 'Camera Controls', hi: 'कैमरा नियंत्रण' },
    content: {
      en: `The Camera Controls page lets you manage all camera sources connected to PEHCHAAN.

How to start a camera:
1. The list shows all configured cameras with their status (active = green dot).
2. Click "Start" next to a stopped camera to activate it.
3. The Live Feed will begin showing video from that camera within a few seconds.

How to add a new camera:
• USB Webcam: Enter the camera index (0 = first webcam, 1 = second, etc.) and an optional label.
• Network Camera: Enter the full RTSP URL (e.g. rtsp://192.168.1.100:554/stream).
• Click "Add Camera" to save and start the camera.

Camera Type — Entry / Exit / Both:
• Every camera can be tagged Entry, Exit, or Both, using the segmented buttons next to its name — in the "Add Camera" form, and via "Edit" on any existing camera's row.
• Entry — a camera at the point where people walk IN (e.g. above the biometric machine at the main gate).
• Exit — a camera on the way OUT (e.g. an inside corridor camera near the exit door). This is the system's only proof that someone actually left — the Attendance and Premises pages both rely on it for accurate session clustering and inside/outside tracking (see those sections for exactly how).
• Both — the default for a camera with no clear direction, or one added before this feature existed. A "Both" camera gives no exit evidence, so gaps around it are treated conservatively, the same as before this feature existed.
• Typical setup: 3 cameras on the main gate set to Entry, 1 camera just inside set to Exit. Without at least one Exit camera configured, the directional logic in Attendance/Premises stays inactive and the system falls back to its older, simpler behaviour.

How to reorder cameras (set the dashboard grid sequence):
• Each camera row has a drag handle (⠿) on its left edge, with its position number next to it.
• Grab a row by that handle and drag it up or down, then drop it where you want.
• This order is exactly the order the feeds appear in the Live Feed multi-camera grid — position 1 is the first (top-left) tile. The order is saved and restored after a restart.

How to stop or remove a camera:
• Click "Stop" to pause detection (camera LED turns off).
• Click "Remove" to permanently delete the camera from the list.
• Removing a camera does NOT delete past detection logs from it.

Tips:
• Camera indices depend on your operating system. If Camera 0 doesn't work, try 1 or 2.
• For phone webcams (DroidCam, etc.), use the RTSP URL shown in the app.
• Put the most important camera at position 1 so it leads the grid.`,
      hi: `Camera Controls पेज से आप PEHCHAAN से जुड़े सभी कैमरा स्रोतों को प्रबंधित कर सकते हैं।

कैमरा कैसे शुरू करें:
1. सूची सभी कॉन्फ़िगर किए गए कैमरों को उनकी स्थिति के साथ दिखाती है (सक्रिय = हरी बिंदी)।
2. बंद कैमरे के पास "Start" पर क्लिक करें।
3. लाइव फीड कुछ ही सेकंड में उस कैमरे से वीडियो दिखाने लगेगी।

नया कैमरा कैसे जोड़ें:
• USB वेबकैम: कैमरा इंडेक्स (0 = पहला वेबकैम, 1 = दूसरा, आदि) और वैकल्पिक लेबल दर्ज करें।
• नेटवर्क कैमरा: पूरा RTSP URL दर्ज करें।
• कैमरा सहेजने और शुरू करने के लिए "Add Camera" पर क्लिक करें।

Camera Type — Entry / Exit / Both:
• हर कैमरे को Entry, Exit, या Both टैग किया जा सकता है — उसके नाम के बगल में दिए गए बटन से — "Add Camera" फॉर्म में, और किसी भी मौजूदा कैमरे की पंक्ति पर "Edit" के ज़रिए।
• Entry — वह कैमरा जहाँ से लोग अंदर आते हैं (जैसे मुख्य गेट पर biometric machine के ऊपर)।
• Exit — बाहर जाने के रास्ते वाला कैमरा (जैसे exit दरवाज़े के पास अंदर का corridor कैमरा)। यही सिस्टम का एकमात्र सबूत है कि कोई वाकई बाहर गया — Attendance और Premises दोनों पेज सही session clustering और inside/outside tracking के लिए इसी पर निर्भर करते हैं (विस्तार से उन्हीं अनुभागों में देखें)।
• Both — किसी भी ऐसे कैमरे के लिए डिफ़ॉल्ट जिसकी कोई स्पष्ट दिशा नहीं है, या जो इस फ़ीचर से पहले जोड़ा गया था। "Both" कैमरा कोई exit सबूत नहीं देता, इसलिए उसके आसपास के गैप पहले जैसे सामान्य तरीके से ही माने जाते हैं।
• सामान्य सेटअप: मुख्य गेट पर 3 कैमरे Entry पर, अंदर 1 कैमरा Exit पर सेट। कम से कम एक Exit कैमरा कॉन्फ़िगर किए बिना, Attendance/Premises की दिशा-आधारित लॉजिक सक्रिय नहीं होती और सिस्टम पुराने, सरल व्यवहार पर वापस चला जाता है।

कैमरों का क्रम कैसे बदलें (डैशबोर्ड ग्रिड अनुक्रम सेट करें):
• प्रत्येक कैमरा पंक्ति के बाएँ किनारे पर एक drag handle (⠿) है, उसके बगल में उसका स्थान नंबर।
• पंक्ति को उस handle से पकड़ें और ऊपर/नीचे खींचकर जहाँ चाहें छोड़ें।
• यह क्रम ठीक वही है जिसमें फ़ीड Live Feed मल्टी-कैमरा ग्रिड में दिखते हैं — स्थान 1 पहला (ऊपर-बाएँ) टाइल है। यह क्रम सहेजा जाता है और रीस्टार्ट के बाद बहाल होता है।

कैमरा कैसे बंद या हटाएं:
• पहचान रोकने के लिए "Stop" पर क्लिक करें।
• सूची से स्थायी रूप से हटाने के लिए "Remove" पर क्लिक करें।
• कैमरा हटाने से उसके पिछले पहचान लॉग नहीं हटते।

सुझाव:
• सबसे महत्वपूर्ण कैमरे को स्थान 1 पर रखें ताकि वह ग्रिड में सबसे पहले आए।`,
    },
  },
  {
    id: 'analyze',
    icon: '🎬',
    title: { en: 'Video Analyze', hi: 'वीडियो विश्लेषण' },
    content: {
      en: `The Video Analyze page lets you upload a recorded video and identify all faces in it.

Supported formats: MP4, AVI, MOV, MKV, WEBM, M4V.

How to use:
1. Click the upload zone or drag and drop a video file into it.
2. The video uploads and the system analyses it frame by frame.
3. A progress bar shows the analysis status.
4. When complete, all detected faces are listed with their names, status, and timestamps.

Filtering results:
• Use the filter bar to show All, Known, Uncertain, or Unknown faces only.

Tips:
• Smaller video files (under 100 MB) analyse faster.
• High-quality, well-lit video gives better recognition results.
• The analysis does NOT create live detection logs — results are shown only on this page.

Common use cases:
• Checking CCTV footage for a specific person.
• Verifying who was present during a specific time period recorded on video.`,
      hi: `वीडियो विश्लेषण पेज से आप एक रिकॉर्डेड वीडियो अपलोड कर सकते हैं और उसमें सभी चेहरों की पहचान कर सकते हैं।

समर्थित प्रारूप: MP4, AVI, MOV, MKV, WEBM, M4V।

उपयोग कैसे करें:
1. अपलोड जोन पर क्लिक करें या वीडियो फ़ाइल को उसमें खींचें और छोड़ें।
2. वीडियो अपलोड होता है और सिस्टम इसे फ्रेम दर फ्रेम विश्लेषण करता है।
3. एक प्रगति बार विश्लेषण स्थिति दिखाता है।
4. पूर्ण होने पर, सभी पहचाने गए चेहरे उनके नाम, स्थिति और टाइमस्टैम्प के साथ सूचीबद्ध होते हैं।

परिणाम फ़िल्टर करना:
• केवल All, Known, Uncertain, या Unknown चेहरे दिखाने के लिए फ़िल्टर बार का उपयोग करें।

सामान्य उपयोग के मामले:
• किसी विशिष्ट व्यक्ति के लिए CCTV फुटेज जाँचना।
• यह सत्यापित करना कि वीडियो पर रिकॉर्ड की गई एक विशिष्ट समय अवधि के दौरान कौन उपस्थित था।`,
    },
  },
  {
    id: 'settings',
    icon: '⚙️',
    title: { en: 'System Settings', hi: 'सिस्टम सेटिंग्स' },
    content: {
      en: `The System Settings page is for Superadmin users only. It controls recognition behaviour, hardware modes, attendance rules, and data retention.

Recognition Threshold:
• The Similarity Threshold slider (30–95%) controls how strict the recognition is.
• Lower value = more permissive (fewer Unknown results, but may cause false matches).
• Higher value = stricter (only very confident matches are called Known).
• Recommended default: 42%.

Execution Provider:
• AUTO — System automatically picks the best mode (GPU if available, else CPU).
• GPU (CUDA) — Forces use of the NVIDIA GPU for faster inference. Disabled if no GPU.
• CPU — Forces CPU-only inference. Slower but always available.

Attendance (see the Attendance Report section for how these are used):
• Grace Period (minutes) — how long after shift start an entry still counts as on-time.
• Late Cutoff After (minutes) — how long after shift start an entry is marked LATE (After 10 AM) and highlighted red.
• Entry Start Time — the official shift start time (HH:MM) used for every late calculation.
• Civilian Late Deduction (₹) — the fine amount per 15-minute late block, for civilians only (capped at 4 blocks/day).

Data Retention (see next section for full details):
• Set how many days logs are kept.
• Set the folder where archives are saved.
• Trigger a manual archive when needed.`,
      hi: `सिस्टम सेटिंग्स पेज केवल Superadmin उपयोगकर्ताओं के लिए है। यह पहचान व्यवहार, हार्डवेयर मोड, उपस्थिति नियम और डेटा प्रतिधारण को नियंत्रित करता है।

Recognition Threshold:
• Similarity Threshold स्लाइडर (30–95%) नियंत्रित करता है कि पहचान कितनी सख्त है।
• कम मान = अधिक उदार (कम Unknown परिणाम, लेकिन गलत मिलान हो सकते हैं)।
• अधिक मान = सख्त (केवल बहुत आश्वस्त मिलान Known कहलाते हैं)।
• अनुशंसित डिफ़ॉल्ट: 42%।

Execution Provider:
• AUTO — सिस्टम स्वचालित रूप से सर्वोत्तम मोड चुनता है।
• GPU (CUDA) — तेज़ inference के लिए NVIDIA GPU उपयोग करता है। GPU नहीं होने पर अक्षम।
• CPU — केवल CPU inference। धीमा लेकिन हमेशा उपलब्ध।

Attendance (विस्तार से Attendance Report अनुभाग में देखें):
• Grace Period (मिनट) — शिफ्ट शुरू होने के कितने मिनट बाद तक एंट्री ऑन-टाइम मानी जाए।
• Late Cutoff After (मिनट) — शिफ्ट शुरू होने के कितने मिनट बाद एंट्री को LATE (After 10 AM) मानकर RED हाइलाइट किया जाए।
• Entry Start Time — आधिकारिक शिफ्ट शुरू होने का समय (HH:MM), हर लेट कैलकुलेशन के लिए उपयोग होता है।
• Civilian Late Deduction (₹) — केवल सिविलियन के लिए हर 15-मिनट लेट ब्लॉक पर फाइन राशि (अधिकतम 4 ब्लॉक/दिन)।`,
    },
  },
  {
    id: 'retention',
    icon: '🗂️',
    title: { en: 'Data Retention & Archives', hi: 'डेटा प्रतिधारण और संग्रह' },
    content: {
      en: `PEHCHAAN stores face detection logs and snapshots in a local database. Without a retention policy, the database grows indefinitely. The Data Retention feature automatically archives and deletes old data.

What gets stored:
• Detection Logs — Every face recognition event (who was seen, when, by which camera).
• Face Snapshots — JPEG images of detected faces saved in the storage folder.
• Face Embeddings — The mathematical representation of registered persons' faces (NEVER deleted — needed for recognition to work).

Retention period range: 40 days to 6 months (180 days).
Presets are 40 / 60 / 90 / 120 / 180 days. Choose what fits your audit/HR requirements and storage. The next purge date and a countdown are always shown in System Settings.

How the auto-archive works:
1. Every day at 2:00 AM the system checks whether the next-purge date has arrived.
2. When it does, BEFORE deleting anything it:
   a. Auto-generates reports over the data being purged — an Attendance report and a Personnel directory — each in CSV, Excel and PDF.
   b. Exports all old detection logs to a CSV file and copies their face snapshots.
   c. Compresses everything (logs + snapshots + the generated reports) into a ZIP archive.
   d. Saves the ZIP and the loose report files into a dated folder inside the export path.
   e. Deletes the archived records from the database and advances the next-purge date by one cycle.
3. Archive naming format: "PECHAAN_DD_MM_YY_to_DD_MM_YY.zip".

How to configure retention (Superadmin only):
1. Go to System Settings → Data Retention section.
2. Select the retention period (40–180 days). Changing it resets the next-purge date to today + the new period.
3. Enter the export path — a folder on the server computer where archives are saved (e.g. C:\\Archives\\PEHCHAAN or /home/user/pehchaan-archives).
4. Click "Save Settings". A warning banner appears in the days before the next scheduled purge.

Manual archive:
• Click "Archive & Purge Now" to run the same archive + report generation + purge immediately.
• A confirmation popup appears before any data is deleted.
• The result shows the archive folder/filename, size, generated reports, and number of records deleted.

Note: Face embeddings (the recognition data for registered persons) are NEVER deleted by this process — including for archived personnel. Everyone keeps being recognised even after their logs are archived.`,
      hi: `PEHCHAAN चेहरा पहचान लॉग और स्नैपशॉट एक स्थानीय डेटाबेस में संग्रहीत करता है। डेटा प्रतिधारण सुविधा पुराने डेटा को स्वचालित रूप से संग्रहित और हटाती है।

क्या संग्रहीत होता है:
• Detection Logs — हर चेहरा पहचान घटना (कौन देखा गया, कब, किस कैमरे से)।
• Face Snapshots — storage फ़ोल्डर में सहेजी गई पहचाने गए चेहरों की JPEG छवियां।
• Face Embeddings — पंजीकृत व्यक्तियों के चेहरों का गणितीय प्रतिनिधित्व (कभी नहीं हटाए जाते)।

प्रतिधारण अवधि सीमा: 40 दिन से 6 महीने (180 दिन)। प्रीसेट: 40 / 60 / 90 / 120 / 180 दिन। अगली purge तिथि और काउंटडाउन हमेशा System Settings में दिखते हैं।

ऑटो-आर्काइव कैसे काम करता है:
1. हर दिन रात 2:00 बजे सिस्टम जाँचता है कि अगली purge तिथि आ गई है या नहीं।
2. जब आती है, कुछ भी हटाने से पहले:
   a. हटाए जाने वाले डेटा पर रिपोर्ट स्वतः बनती हैं — एक Attendance रिपोर्ट और एक Personnel निर्देशिका — प्रत्येक CSV, Excel और PDF में।
   b. सभी पुराने detection logs CSV में निर्यात होते हैं और उनके face snapshots कॉपी होते हैं।
   c. सब कुछ (logs + snapshots + बनाई गई रिपोर्ट) ZIP में संपीड़ित होता है।
   d. ZIP और रिपोर्ट फ़ाइलें export path के अंदर एक दिनांकित फ़ोल्डर में सहेजी जाती हैं।
   e. संग्रहित रिकॉर्ड डेटाबेस से हटते हैं और अगली purge तिथि एक चक्र आगे बढ़ती है।
3. संग्रह नामकरण प्रारूप: "PECHAAN_DD_MM_YY_to_DD_MM_YY.zip"।

प्रतिधारण कैसे कॉन्फ़िगर करें (केवल Superadmin):
1. System Settings → Data Retention section पर जाएं।
2. प्रतिधारण अवधि चुनें (40–180 दिन)। बदलने पर अगली purge तिथि आज + नई अवधि पर रीसेट होती है।
3. export path दर्ज करें — सर्वर कंप्यूटर पर एक फ़ोल्डर पथ।
4. "Save Settings" पर क्लिक करें। अगले purge से पहले के दिनों में एक चेतावनी बैनर दिखता है।

नोट: पंजीकृत व्यक्तियों के Face embeddings इस प्रक्रिया द्वारा कभी नहीं हटाए जाते — आर्काइव किए गए कर्मियों सहित।`,
    },
  },
  {
    id: 'hierarchy',
    icon: '🎖️',
    title: { en: 'Personnel Hierarchy & Ranks/Arms Reference', hi: 'कार्मिक पदानुक्रम और रैंक/आर्म्स संदर्भ' },
    content: {
      en: `One combined reference: PART 1 is a visual map of exactly what the Register form asks for on each track (Military / Civilian) — this mirrors the live dropdowns in personnelData.js, not an illustrative example. PART 2 below it spells out what every rank, arm, and abbreviation actually means. Fields marked (free text) accept any value you type (with autocomplete suggestions from past entries); everything else is a fixed dropdown. Rank shows the short form (in brackets) next to the full name — the short form is what appears in front of the name everywhere in reports.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
PART 1 — REGISTER FORM FIELD MAP
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
PEHCHAAN registers two tracks:
  → Military (MIL)
  → Civilian (CIV)

Military (MIL)
│
├── Category *  (dropdown — also drives which Ranks are offered)
│   ├── Officer  → Rank *: General Officer (Gen) · Colonel (Col) · Lieutenant Colonel (Lt Col) ·
│   │                      Major (Maj) · Captain (Capt) · Lieutenant (Lt)
│   ├── JCO      → Rank *: Subedar Major (Sub Maj) · Subedar (Sub) · Naib Subedar (Nb Sub)
│   └── OR       → Rank *: Havildar (Hav) · Naik (Nk) · Lance Naik (L/NK) · Sepoy (Sep)
│
├── Arm / Service *  (dropdown + "Other…" free text)
│   └── Infantry · Armoured Corps · Artillery · Engineers · Signals · Army Aviation ·
│       Army Air Defence · ASC · AOC · EME · AMC · Military Intelligence · AEC · MP ·
│       JAT · RAJ RIF · SIKH
│
├── Unit *          (free text, e.g. "509 Army Base Wksp EME")
├── Appointment *   (free text, e.g. "OC", "2IC", "MTO")
├── Section         (free text, optional)
└── Regimental Number *  (free text, must end in a capital check-letter, e.g. "14827634L" —
                          typed lowercase letters are auto-capitalised as you type)

Civilian (CIV)
│
├── Group *      (dropdown): HQ · WM · PM
├── Category *   (dropdown): NIP (Non-Industrial Personnel) · IP (Industrial Personnel)
│
├── If Category = IP (Industrial) →
│   └── Trade *  (dropdown + "Other…"): TCM · Fitter Mech · Arm Mech · Blacksmith · VMAA/FV ·
│                 Welder · Electrician · RPM/Upholster · Paint Buffer · Attendant · Machinist ·
│                 Instrument Maker · Electroplater · VMM · Grinder · Moulder · Turner · TCS ·
│                 PTA/BDEC · Others
│
├── If Category = NIP (Non-Industrial) →
│   ├── Designation Group *  (dropdown, pick first): Administrative Staff · Technical Staff ·
│   │                          Multi Tasking Staff (MTS) · NCUE Staff · Contract / Outsourced
│   └── Designation *  (dropdown, filtered by the group above), e.g.:
│         Administrative Staff → Office Superintendent · Clerk · Stenographer Grade-II ·
│           Foreman · Chargeman · Lab Assistant · Civilian Motor Driver · Store Superintendent ·
│           Store Keeper · Storeman · SNT · IHNT · Telephone Operator
│         Technical Staff → Draughtsman · Draughtsman Grade · Surveyor · Fire Engine Driver ·
│           Fireman · LHFire · MTS (Messenger)
│         Multi Tasking Staff (MTS) → Messenger · Orderly · Searcher · Safaiwala (Hospital) ·
│           Safaiwala (Workshop) · Chowkidar · Gardener (MTS)
│         NCUE Staff → Safaiwala · Mali · Cook · Barber · Tailor
│         Contract / Outsourced → Canteen Supervisor · Tea Vendor
│
├── Section  (free text, optional — e.g. workshop/department)
└── Personal Number *  (free text, e.g. "C-204517")

Notes:
• "* " marks a required field. "Other…" lets you type a value not in the list — it's still
  saved and searchable, just not pre-suggested next time.
• Designation Group and Designation are stored on the same underlying columns military uses
  for Category/Appointment — this is an internal detail, invisible in the UI.
• Unit, Appointment and Section are deliberately free text with autocomplete, not a locked
  dropdown — real establishments have far more unit/department names than any fixed list could
  cover, and locking them would block registering someone whose exact title isn't pre-listed.
• The Ranks, Arms & Abbreviations reference for every term above follows directly below (Part 2).

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
PART 2 — RANKS, ARMS & ABBREVIATIONS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Complete reference for every rank, arm, and term used in PEHCHAAN.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
OFFICER RANKS  (highest → lowest)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Gen       — General Officer
Col       — Colonel
Lt Col    — Lieutenant Colonel
Maj       — Major
Capt      — Captain
Lt        — Lieutenant

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
JCO RANKS  (Junior Commissioned Officers)  (highest → lowest)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Sub Maj   — Subedar Major
Sub       — Subedar
Nb Sub    — Naib Subedar

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
OR RANKS  (Other Ranks)  (highest → lowest)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Hav       — Havildar
Nk        — Naik
L/NK      — Lance Naik
Sep       — Sepoy

(These short forms are what shows in front of the name on cards and in
report Rank columns — the Register form stores and shows the full name.)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
ARMS & SERVICES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Infantry               — Infantry
Armoured Corps         — Armoured Corps
Artillery               — Regiment of Artillery
Engineers               — Corps of Engineers (Sappers & Miners)
Signals                 — Corps of Signals
Army Aviation           — Army Aviation Corps
Army Air Defence        — Army Air Defence (AAD)
ASC                      — Army Service Corps
AOC                      — Army Ordnance Corps
EME                      — Corps of Electronics and Mechanical Engineers
AMC                      — Army Medical Corps
Military Intelligence   — Corps of Military Intelligence
AEC                      — Army Education Corps
MP                       — Corps of Military Police
JAT                      — Jat Regiment
RAJ RIF                 — Rajputana Rifles
SIKH                     — Sikh Regiment
(+ "Other…" — type any arm/service not in this list)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CATEGORIES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Officer   — Commissioned Officers (Lt to Gen)
JCO       — Junior Commissioned Officers (Nb Sub to Sub Maj)
OR        — Other Ranks (Sep to Hav)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CIVILIAN TERMS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
NIP       — Non-Industrial Personnel
              (Administrative / technical / support staff — has a Designation
              Group + Designation instead of a Trade; see Part 1 above)
IP        — Industrial Personnel
              (Skilled trade workers — has a Trade instead of a Designation)
HQ        — Headquarters
WM        — Workshop Manager
PM        — Production Manager (or Pay Master, depending on establishment)
MTS       — Multi Tasking Staff (an NIP Designation Group: Messenger, Orderly, Chowkidar, etc.)
NCUE      — An NIP Designation Group covering Safaiwala, Mali, Cook, Barber, Tailor

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
SYSTEM TERMS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
PEHCHAAN  — "Identity / Recognition" (Hindi: पहचान)
              Personnel Entries through Holistic Computer-Aided Attendance and Networking
PEHCHAAN ID — Unique role-path identifier auto-generated for every person.
              Format: PEH / ARM / UNIT / CATEGORY / SEQ
              Example (Military): PEH/EME/509-ABW/OFFR/0042
              Example (Civilian, IP/Trade): PEH/HQ/IP/WELDER/0007
              Example (Civilian, NIP/Designation): PEH/HQ/NIP/CLERK/0008
Regimental No. — Unique service number for military personnel
Personal No.   — Unique number for civilian defence employees
Embedding      — Mathematical face fingerprint stored for recognition (512-dimensional vector)
Similarity %   — How closely a detected face matches a stored embedding (higher = more certain)`,
      hi: `यह ठीक वही दिखाता है जो Register फॉर्म हर ट्रैक में माँगता है — यह personnelData.js की असली dropdown लिस्ट को दर्शाता है, कोई काल्पनिक उदाहरण नहीं। "(free text)" लिखे फ़ील्ड में आप कुछ भी टाइप कर सकते हैं (पुरानी एंट्री से autocomplete सुझाव के साथ); बाकी सभी फ़िक्स्ड dropdown हैं। Rank में पूरा नाम और साथ में (कोष्ठक में) छोटा रूप दिखता है — यही छोटा रूप हर रिपोर्ट में नाम के आगे दिखता है।

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
भाग 1 — REGISTER फॉर्म फ़ील्ड मैप
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
PEHCHAAN दो ट्रैक में पंजीकरण करता है:
  → Military (MIL)
  → Civilian (CIV)

Military (MIL)
│
├── Category *  (dropdown — इसी से तय होता है कि कौन-सी Rank लिस्ट दिखेगी)
│   ├── Officer  → Rank *: General Officer (Gen) · Colonel (Col) · Lieutenant Colonel (Lt Col) ·
│   │                      Major (Maj) · Captain (Capt) · Lieutenant (Lt)
│   ├── JCO      → Rank *: Subedar Major (Sub Maj) · Subedar (Sub) · Naib Subedar (Nb Sub)
│   └── OR       → Rank *: Havildar (Hav) · Naik (Nk) · Lance Naik (L/NK) · Sepoy (Sep)
│
├── Arm / Service *  (dropdown + "Other…" फ्री टेक्स्ट)
│   └── Infantry · Armoured Corps · Artillery · Engineers · Signals · Army Aviation ·
│       Army Air Defence · ASC · AOC · EME · AMC · Military Intelligence · AEC · MP ·
│       JAT · RAJ RIF · SIKH
│
├── Unit *          (फ्री टेक्स्ट, जैसे "509 Army Base Wksp EME")
├── Appointment *   (फ्री टेक्स्ट, जैसे "OC", "2IC", "MTO")
├── Section         (फ्री टेक्स्ट, वैकल्पिक)
└── Regimental Number *  (फ्री टेक्स्ट, आख़िर में capital check-letter अनिवार्य, जैसे "14827634L" —
                          छोटे अक्षर टाइप करने पर वे अपने-आप capital हो जाते हैं)

Civilian (CIV)
│
├── Group *     (dropdown): HQ · WM · PM
├── Category *  (dropdown): NIP (Non-Industrial Personnel) · IP (Industrial Personnel)
│
├── अगर Category = IP (Industrial) →
│   └── Trade *  (dropdown + "Other…"): TCM · Fitter Mech · Arm Mech · Blacksmith · VMAA/FV ·
│                 Welder · Electrician · RPM/Upholster · Paint Buffer · Attendant · Machinist ·
│                 Instrument Maker · Electroplater · VMM · Grinder · Moulder · Turner · TCS ·
│                 PTA/BDEC · Others
│
├── अगर Category = NIP (Non-Industrial) →
│   ├── Designation Group *  (dropdown, पहले चुनें): Administrative Staff · Technical Staff ·
│   │                          Multi Tasking Staff (MTS) · NCUE Staff · Contract / Outsourced
│   └── Designation *  (dropdown, ऊपर वाले group से filter होता है)
│
├── Section  (फ्री टेक्स्ट, वैकल्पिक — जैसे workshop/department)
└── Personal Number *  (फ्री टेक्स्ट, जैसे "C-204517")

नोट:
• "* " का मतलब है ज़रूरी फ़ील्ड। "Other…" चुनकर लिस्ट से बाहर का कोई भी मान टाइप कर सकते हैं — वह भी
  सेव और खोजने योग्य रहेगा, बस अगली बार पहले से सुझाया नहीं जाएगा।
• Designation Group और Designation असल में उन्हीं columns में सेव होते हैं जो military के
  Category/Appointment के लिए उपयोग होते हैं — यह सिर्फ़ internal detail है, UI में नहीं दिखता।
• Unit, Appointment और Section जान-बूझकर फ्री टेक्स्ट (autocomplete के साथ) रखे गए हैं, फ़िक्स्ड
  dropdown नहीं — असली इकाइयों में इतने सारे unit/department नाम होते हैं कि कोई भी फ़िक्स्ड लिस्ट पूरी
  नहीं पड़ेगी, और लॉक करने से किसी ऐसे व्यक्ति का पंजीकरण रुक सकता है जिसका सही title लिस्ट में नहीं है।
• हर संक्षेपाक्षर का पूरा अर्थ ठीक नीचे भाग 2 में दिया गया है।

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
भाग 2 — रैंक, आर्म्स और संक्षेपाक्षर
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
PEHCHAAN में उपयोग किए गए सभी संक्षेपाक्षरों, रैंकों और शर्तों का पूर्ण संदर्भ।

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
अधिकारी रैंक  (उच्चतम → निम्नतम)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Gen       — जनरल ऑफिसर
Col       — कर्नल
Lt Col    — लेफ्टिनेंट कर्नल
Maj       — मेजर
Capt      — कैप्टन
Lt        — लेफ्टिनेंट

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
JCO रैंक  (जूनियर कमीशन अधिकारी)  (उच्चतम → निम्नतम)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Sub Maj   — सूबेदार मेजर
Sub       — सूबेदार
Nb Sub    — नायब सूबेदार

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
OR रैंक  (अन्य रैंक)  (उच्चतम → निम्नतम)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Hav       — हवलदार
Nk        — नायक
L/NK      — लांस नायक
Sep       — सिपाही

(यही छोटे रूप कार्ड और रिपोर्ट के Rank कॉलम में नाम के आगे दिखते हैं — Register फॉर्म पूरा नाम सेव और दिखाता है।)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
आर्म्स और सेवाएं
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Infantry               — इन्फेंट्री
Armoured Corps         — आर्मर्ड कोर
Artillery               — आर्टिलरी रेजिमेंट
Engineers               — इंजीनियर्स कोर (सैपर्स एवं माइनर्स)
Signals                 — सिग्नल कोर
Army Aviation           — आर्मी एविएशन कोर
Army Air Defence        — आर्मी एयर डिफेंस (AAD)
ASC                      — आर्मी सर्विस कोर
AOC                      — आर्मी ऑर्डिनेंस कोर
EME                      — इलेक्ट्रॉनिक्स और मैकेनिकल इंजीनियर्स कोर
AMC                      — आर्मी मेडिकल कोर
Military Intelligence   — मिलिटरी इंटेलिजेंस कोर
AEC                      — आर्मी एजुकेशन कोर
MP                       — मिलिटरी पुलिस कोर
JAT                      — जाट रेजिमेंट
RAJ RIF                 — राजपूताना राइफल्स
SIKH                     — सिख रेजिमेंट
(+ "Other…" — लिस्ट में न होने वाला कोई भी arm/service टाइप करें)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
श्रेणियां
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Officer   — कमीशन अधिकारी (Lt से Gen)
JCO       — जूनियर कमीशन अधिकारी (Nb Sub से Sub Maj)
OR        — अन्य रैंक (Sep से Hav)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
नागरिक शर्तें
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
NIP       — गैर-औद्योगिक कर्मी (प्रशासनिक/तकनीकी/सपोर्ट स्टाफ — Trade की जगह
              Designation Group + Designation होता है; देखें ऊपर भाग 1)
IP        — औद्योगिक कर्मी (कुशल ट्रेड कर्मचारी — Designation की जगह Trade होता है)
HQ        — मुख्यालय
WM        — वर्कशॉप मैनेजर
PM        — प्रोडक्शन मैनेजर / पे मास्टर
MTS       — Multi Tasking Staff (एक NIP Designation Group)
NCUE      — एक NIP Designation Group (Safaiwala, Mali, Cook, Barber, Tailor)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
सिस्टम शर्तें
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
PEHCHAAN  — "पहचान" — Personnel Entries through Holistic Computer-Aided Attendance and Networking
PEHCHAAN ID — प्रत्येक व्यक्ति के लिए स्वतः-बनाई गई अद्वितीय role-path पहचान।
              प्रारूप: PEH / ARM / UNIT / CATEGORY / SEQ
Regimental No. — सैन्य कर्मियों के लिए अद्वितीय सेवा संख्या
Personal No.   — नागरिक रक्षा कर्मचारियों के लिए अद्वितीय संख्या
Embedding      — पहचान के लिए संग्रहीत गणितीय चेहरा फिंगरप्रिंट
Similarity %   — पहचाने गए चेहरे और संग्रहीत embedding के बीच मिलान प्रतिशत`,
    },
  },
  {
    id: 'troubleshoot',
    icon: '🔧',
    title: { en: 'Troubleshooting', hi: 'समस्या निवारण' },
    content: {
      en: `Common issues and how to fix them:

RECOGNITION ISSUES
━━━━━━━━━━━━━━━━
Problem: Person is always showing as Unknown
Fix:
• Add more face photos for that person (go to Persons List → Add Photos).
• Improve lighting near the camera.
• Lower the Similarity Threshold in System Settings (try 38–42%).
• Ensure the person's face is fully visible and not at an extreme angle.

Problem: Wrong person is being recognised
Fix:
• Raise the Similarity Threshold slightly (try 50–55%).
• Delete duplicate or bad-quality photos from the Persons List.
• Ensure photos were taken under similar lighting as the camera environment.

CAMERA ISSUES
━━━━━━━━━━━━━
Problem: Camera not starting / black screen
Fix:
• Check the Cameras page — make sure the camera is set to "Start".
• Verify no other application is using the camera.
• Try a different USB port if using a USB camera.
• Restart the backend server.

Problem: Low FPS / slow video
Fix:
• Check System Settings → switch to CPU or AUTO mode.
• Close other heavy applications running on the same computer.
• Lower the camera resolution in the .env file (CAMERA_CAPTURE_WIDTH).

DATA & EXPORT ISSUES
━━━━━━━━━━━━━━━━━━
Problem: Attendance shows wrong status
Fix:
• Open the Data Log and verify that detection events were recorded for that person and date.
• Check the camera was running on that day.
• The attendance calculation depends on Shift Hours settings — confirm they are correct.
• If a whole gap (e.g. a lunch break) is wrongly credited as working time, check the Cameras page — this happens when no camera is tagged "Exit", so the system has no proof the person ever left (see the Attendance Report and Cameras sections).
• If a civilian's fine looks wrong, check the Grace Period / Late Cutoff / Entry Start Time / Civilian Late Deduction values in System Settings → Attendance.

Problem: Export CSV is empty
Fix:
• Apply your date filters before exporting.
• Ensure the date range includes days when the camera was active.

Problem: Archive & Purge fails
Fix:
• Ensure the Export Path in Data Retention settings is set to a valid, writable folder.
• Check that there is enough disk space at the export location.
• Verify the folder path is accessible from the server computer (not a network path that may be disconnected).`,
      hi: `सामान्य समस्याएं और उन्हें कैसे ठीक करें:

पहचान समस्याएं
━━━━━━━━━━━━━━━━
समस्या: व्यक्ति हमेशा Unknown दिख रहा है
समाधान:
• उस व्यक्ति के लिए अधिक चेहरे की फ़ोटो जोड़ें।
• कैमरे के पास प्रकाश व्यवस्था सुधारें।
• System Settings में Similarity Threshold कम करें।

समस्या: गलत व्यक्ति पहचाना जा रहा है
समाधान:
• Similarity Threshold थोड़ा बढ़ाएं।
• Persons List से डुप्लिकेट या खराब-गुणवत्ता वाली फ़ोटो हटाएं।

कैमरा समस्याएं
━━━━━━━━━━━━━━━
समस्या: कैमरा शुरू नहीं हो रहा / काली स्क्रीन
समाधान:
• Cameras पेज जाँचें — सुनिश्चित करें कि कैमरा "Start" पर सेट है।
• सुनिश्चित करें कि कोई अन्य ऐप कैमरा उपयोग नहीं कर रहा।
• USB कैमरे के लिए अलग USB पोर्ट आज़माएं।
• बैकएंड सर्वर पुनः शुरू करें।

डेटा और निर्यात समस्याएं
━━━━━━━━━━━━━━━━━━━━━
समस्या: उपस्थिति गलत स्थिति दिखाती है
समाधान:
• डेटा लॉग खोलें और सत्यापित करें कि उस व्यक्ति और तारीख के लिए पहचान घटनाएं दर्ज थीं।
• जाँचें कि उस दिन कैमरा चल रहा था।
• अगर कोई पूरा गैप (जैसे लंच ब्रेक) गलती से working time मान लिया गया है, तो Cameras पेज जाँचें — ऐसा तब होता है जब कोई कैमरा "Exit" पर टैग नहीं है, इसलिए सिस्टम के पास व्यक्ति के बाहर जाने का कोई सबूत नहीं होता (देखें Attendance Report और Cameras अनुभाग)।
• अगर किसी सिविलियन का फाइन गलत लग रहा है, तो System Settings → Attendance में Grace Period / Late Cutoff / Entry Start Time / Civilian Late Deduction की वैल्यू जाँचें।

समस्या: Archive & Purge विफल होता है
समाधान:
• सुनिश्चित करें कि Export Path एक वैध, लिखने योग्य फ़ोल्डर है।
• सुनिश्चित करें कि निर्यात स्थान पर पर्याप्त डिस्क स्थान है।`,
    },
  },
  {
    id: 'exe-troubleshoot',
    icon: '💻',
    title: { en: 'Installer & Camera Setup Troubleshooting', hi: 'इंस्टॉलर और कैमरा सेटअप समस्या निवारण' },
    content: {
      en: `This section covers problems with the PECHAAN desktop application itself (installing, launching, updating) and step-by-step help connecting RTSP and USB cameras. For in-app usage issues (recognition, exports, attendance), see the Troubleshooting section instead.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
INSTALLING & LAUNCHING
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Problem: Installer shows a SmartScreen / antivirus warning
Fix:
• This is expected for an unsigned installer — click "More info" → "Run anyway" (SmartScreen), or add an exception in your antivirus.
• If your organisation has code-signed the installer, this warning should not appear; contact your administrator if it does.

Problem: "The PECHAAN service stopped unexpectedly (exit code N)" right after the loading screen
Fix:
• This means the background engine (pehchan-backend.exe) crashed while starting up — the app itself never got a chance to load.
• Reinstall using the latest installer build — this exact error was caused by a packaging bug (a required internal module was missing from the build) that has been fixed; older installers built before the fix will show it.
• If it still happens after reinstalling: check Task Manager for antivirus/EDR software that may be quarantining pehchan-backend.exe (it is a large, unsigned executable, which some antivirus heuristics flag) — add an exception for the install folder.
• Confirm the install folder actually contains a "backend" subfolder with pehchan-backend.exe and a large "_internal" folder next to it (several GB, mostly model files) — an interrupted or incomplete install can leave this missing.

Problem: App window opens blank/white, or a black console-style window flashes briefly then the app freezes
Fix:
• A brief flash is normal for certain background checks (e.g. GPU detection) on some Windows setups — it should not repeat constantly or freeze the app. If it does, update to the latest installer build, which fixed a bug where GPU detection could flash a window and freeze the whole app while it ran.
• If the window stays blank: close and reopen the app once — the backend engine can take 10–30 seconds to fully initialise (loading the face recognition models) the very first time after each restart.
• Still blank after a minute: check `+ '`%APPDATA%\\Pehchan\\pehchan-console.log`' + ` and `+ '`%APPDATA%\\Pehchan\\pehchan-backend.log`' + ` (Windows) for the actual error — these are created fresh on every launch and contain the full startup log.

Problem: App takes a long time to open on first launch ("Starting the recognition engine…")
Fix:
• This is normal the very first time after install or after a Windows update — the face recognition models are being loaded and, on the very first run, InsightFace may prepare some internal caches. Subsequent launches are much faster.
• If it never finishes (stuck more than 2–3 minutes): check the log files mentioned above, and confirm the "models" folder inside the install directory actually contains the .onnx model files (an incomplete install/copy can leave these missing or truncated).

Problem: GPU mode doesn't seem to be used even though "GPU" is selected in Settings
Fix:
• GPU acceleration needs a compatible NVIDIA GPU with a recent driver (for CUDA) — on a machine with only an integrated/Intel GPU, or an older NVIDIA driver, the system automatically falls back to CPU even in GPU/AUTO mode. This is expected, not a bug — check System Settings → GPU Model/VRAM to see what was actually detected.
• Switch to AUTO mode — it always picks the best available option and never fails outright.
• Recognition still works correctly on CPU, just somewhat slower per frame; this does not affect accuracy.

Problem: Update / reinstall doesn't seem to change anything
Fix:
• Fully close the app (check Task Manager for any leftover pehchan-backend.exe process and end it) before reinstalling.
• Your data (personnel, logs, settings) lives separately from the installed program files, under `+ '`%APPDATA%\\Pehchan`' + ` — reinstalling the app never touches or deletes this, so it's always safe to update.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CONNECTING A USB CAMERA
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
1. Plug the camera into a USB port directly on the computer (avoid unpowered USB hubs — webcams can be picky about power).
2. Go to Camera Controls → Add Camera → USB Webcam, and enter a Camera Index — start with 0 (the first/only webcam on most machines), try 1, 2, 3… if that doesn't show video, since the index depends on what order Windows enumerated your devices.
3. If NO index shows video at all:
   • Open Windows Settings → Privacy & Security → Camera, and make sure "Let apps access your camera" AND "Let desktop apps access your camera" are both ON — Windows silently blocks camera access otherwise, with no error shown in PECHAAN.
   • Make sure no other application (Zoom, Teams, another browser tab, the Windows Camera app) is currently using the camera — most webcams only allow one application at a time.
   • Try a different USB port (preferably USB directly on the motherboard/laptop chassis, not a hub).
   • Unplug and replug the camera, then click "Add Camera" again.
4. If video is very dark, distorted, or low frame-rate: this is usually the webcam driver's own auto-exposure/quality settings — try the manufacturer's own software (if any) to adjust it, since PECHAAN uses whatever the driver provides.
5. For a phone used as a webcam (DroidCam, IP Webcam, etc.): these usually present themselves as an RTSP or HTTP stream, not a USB index — use the Network Camera / RTSP option instead (see below) with the URL shown in that phone app.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CONNECTING AN RTSP / NETWORK CAMERA (CCTV, NVR, DVR, IP camera)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
What you need first: the camera/NVR's IP address on your local network, its RTSP port (554 by default), the stream path, and a username/password if the camera requires login.

Typical RTSP URL shape:
  rtsp://USERNAME:PASSWORD@IP_ADDRESS:PORT/STREAM_PATH
  Example: rtsp://admin:admin123@192.168.1.64:554/Streaming/Channels/101

How to find your camera's exact URL:
1. Check the camera/NVR/DVR manufacturer's manual or configuration page (usually accessible by typing the device's IP address into a web browser) — most brands document their RTSP path format there.
2. Common brand path patterns (verify with your specific model, as firmware versions vary):
   • Hikvision / clones      → rtsp://user:pass@IP:554/Streaming/Channels/101 (channel 1, main stream) or /102 (sub/lower-res stream)
   • Dahua / clones          → rtsp://user:pass@IP:554/cam/realmonitor?channel=1&subtype=0
   • Generic ONVIF cameras   → rtsp://user:pass@IP:554/onvif1 or check the camera's own web UI for an "RTSP URL" field
3. Find the camera's IP address: check your router's connected-devices list, or the NVR/DVR's own network settings menu.
4. TEST the URL in VLC Media Player first (Media → Open Network Stream → paste the URL) before adding it to PECHAAN — if VLC can't play it, PECHAAN won't be able to either; this isolates whether the problem is the URL/camera or the PECHAAN app.
5. Once VLC confirms the stream works, go to Camera Controls → Add Camera → Network Camera, paste the same URL, give it a label, and click "Add Camera".

Common RTSP problems:
Problem: Camera added but shows no video / times out
Fix:
• Re-test the exact same URL in VLC — if VLC also fails, the problem is the camera/network, not PECHAAN.
• Confirm the computer running PECHAAN is on the same network/VLAN as the camera (or has a routed path to it) — RTSP over the open internet without a VPN is not recommended and rarely configured correctly on first try.
• Double-check the username/password — many cameras ship with a default password that installers change, or lock out RTSP after repeated failed logins for a few minutes.
• Try the camera's sub-stream (usually a lower resolution, e.g. channel "102" on Hikvision) — some cameras' main high-resolution stream is IDR/bitrate-limited in ways certain decoders struggle with.
• Check the camera isn't already at its maximum number of simultaneous RTSP client connections (many budget cameras allow only 1–2 concurrent viewers) — close VLC or any other viewer before/while testing in PECHAAN.

Problem: Video is very laggy / keeps disconnecting
Fix:
• Prefer a wired Ethernet connection for the camera/NVR over Wi-Fi where possible.
• Lower the camera's own recording resolution/bitrate in its manufacturer web UI, or use the sub-stream instead of the main stream.
• Make sure the network switch/router between the camera and the PECHAAN computer isn't saturated by other heavy traffic.

Problem: Special characters in the password break the URL
Fix:
• URL-encode special characters in the password (e.g. @ becomes %40, : becomes %3A, / becomes %2F) when building the RTSP URL, or change the camera's password to avoid special characters entirely.

After a camera is added and working, remember to set its Camera Type — Entry / Exit / Both (see the Camera Controls section) — this is what powers accurate Attendance and Premises tracking; a camera left on "Both" gives no exit evidence and falls back to simpler, less precise logic.`,
      hi: `यह अनुभाग PECHAAN डेस्कटॉप ऐप से जुड़ी समस्याओं (इंस्टॉल, लॉन्च, अपडेट) और RTSP/USB कैमरा जोड़ने में मदद करता है। ऐप के अंदर की समस्याओं (पहचान, निर्यात, उपस्थिति) के लिए Troubleshooting अनुभाग देखें।

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
इंस्टॉल और लॉन्च
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
समस्या: इंस्टॉलर पर SmartScreen / एंटीवायरस चेतावनी दिखती है
समाधान:
• unsigned इंस्टॉलर के लिए यह सामान्य है — "More info" → "Run anyway" पर क्लिक करें, या एंटीवायरस में exception जोड़ें।

समस्या: लोडिंग स्क्रीन के तुरंत बाद "The PECHAAN service stopped unexpectedly (exit code N)"
समाधान:
• इसका मतलब है बैकग्राउंड इंजन (pehchan-backend.exe) शुरू होते समय क्रैश हो गया।
• नवीनतम इंस्टॉलर से दोबारा इंस्टॉल करें — यह ठीक यही त्रुटि एक पैकेजिंग बग (एक ज़रूरी internal module बिल्ड में शामिल नहीं था) के कारण होती थी, जो अब ठीक कर दी गई है; पुराने इंस्टॉलर में यह दिख सकती है।
• फिर भी हो तो: Task Manager में देखें कि कोई एंटीवायरस/EDR सॉफ़्टवेयर pehchan-backend.exe को quarantine तो नहीं कर रहा — install फ़ोल्डर के लिए exception जोड़ें।
• जाँचें कि install फ़ोल्डर में "backend" सबफ़ोल्डर, pehchan-backend.exe, और उसके बगल में एक बड़ा "_internal" फ़ोल्डर (कई GB, ज़्यादातर मॉडल फ़ाइलें) मौजूद है — अधूरा इंस्टॉल यह गायब कर सकता है।

समस्या: ऐप विंडो खाली/सफ़ेद खुलती है, या एक काली कंसोल जैसी विंडो थोड़ी देर के लिए दिखकर ऐप फ्रीज़ हो जाता है
समाधान:
• कुछ Windows सेटअप पर कुछ बैकग्राउंड जाँच (जैसे GPU detection) के लिए एक संक्षिप्त फ़्लैश सामान्य है — यह बार-बार नहीं होना चाहिए या ऐप को फ्रीज़ नहीं करना चाहिए। अगर ऐसा हो, तो नवीनतम इंस्टॉलर पर अपडेट करें, जिसमें यह बग ठीक कर दिया गया है।
• अगर विंडो खाली ही रहे: ऐप बंद करके दोबारा खोलें — हर रीस्टार्ट के बाद बैकएंड इंजन को पूरी तरह शुरू होने में (face recognition मॉडल लोड करने में) पहली बार 10–30 सेकंड लग सकते हैं।
• एक मिनट बाद भी खाली हो: `+ '`%APPDATA%\\Pehchan\\pehchan-console.log`' + ` और `+ '`%APPDATA%\\Pehchan\\pehchan-backend.log`' + ` जाँचें — इनमें हर लॉन्च का पूरा लॉग होता है।

समस्या: पहली बार ऐप खुलने में बहुत समय लगता है ("Starting the recognition engine…")
समाधान:
• इंस्टॉल के बाद या Windows अपडेट के बाद पहली बार यह सामान्य है — face recognition मॉडल लोड हो रहे होते हैं। अगली बार से यह तेज़ होगा।
• 2–3 मिनट से ज़्यादा अटका रहे तो: ऊपर बताए लॉग फ़ाइलें जाँचें, और सुनिश्चित करें कि install फ़ोल्डर के अंदर "models" फ़ोल्डर में .onnx फ़ाइलें मौजूद हैं।

समस्या: Settings में "GPU" चुनने पर भी GPU मोड उपयोग नहीं हो रहा लगता
समाधान:
• GPU acceleration के लिए एक compatible NVIDIA GPU और हाल का ड्राइवर चाहिए (CUDA के लिए) — सिर्फ़ integrated/Intel GPU वाली मशीन पर, सिस्टम स्वतः CPU पर वापस चला जाता है, भले ही GPU/AUTO मोड चुना हो। यह सामान्य व्यवहार है, बग नहीं — System Settings → GPU Model/VRAM में देखें कि असल में क्या detect हुआ।
• AUTO मोड चुनें — यह हमेशा सबसे अच्छा उपलब्ध विकल्प चुनता है और कभी पूरी तरह विफल नहीं होता।
• CPU पर भी पहचान सही ढंग से काम करती है, बस प्रति-फ्रेम थोड़ी धीमी — सटीकता पर कोई असर नहीं।

समस्या: Update / फिर से इंस्टॉल करने से कुछ बदलता नहीं दिखता
समाधान:
• फिर से इंस्टॉल करने से पहले ऐप पूरी तरह बंद करें (Task Manager में बचा हुआ pehchan-backend.exe प्रोसेस जाँचें और समाप्त करें)।
• आपका डेटा (personnel, logs, settings) प्रोग्राम फ़ाइलों से अलग `+ '`%APPDATA%\\Pehchan`' + ` में रहता है — फिर से इंस्टॉल करने से यह कभी नहीं छूता या हटता, इसलिए अपडेट करना हमेशा सुरक्षित है।

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
USB कैमरा जोड़ना
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
1. कैमरे को कंप्यूटर के USB पोर्ट में सीधे लगाएं (बिना पावर वाले USB hub से बचें)।
2. Camera Controls → Add Camera → USB Webcam पर जाएं, और Camera Index दर्ज करें — 0 से शुरू करें, वीडियो न दिखे तो 1, 2, 3… आज़माएं।
3. अगर कोई भी index वीडियो न दिखाए:
   • Windows Settings → Privacy & Security → Camera में जाएं, और सुनिश्चित करें "Let apps access your camera" तथा "Let desktop apps access your camera" दोनों ON हैं — Windows बिना कोई त्रुटि दिखाए कैमरा एक्सेस रोक सकता है।
   • सुनिश्चित करें कोई और ऐप (Zoom, Teams, Windows Camera ऐप) कैमरा उपयोग नहीं कर रहा।
   • अलग USB पोर्ट आज़माएं (hub की जगह सीधे मदरबोर्ड/लैपटॉप पर)।
   • कैमरा निकालकर फिर से लगाएं, फिर "Add Camera" दोबारा क्लिक करें।
4. वीडियो बहुत अंधेरा/धुंधला/धीमा हो तो: यह आमतौर पर वेबकैम ड्राइवर की अपनी सेटिंग है — निर्माता के सॉफ़्टवेयर से समायोजित करें।
5. फ़ोन को वेबकैम की तरह उपयोग करने पर (DroidCam, IP Webcam आदि): ये आमतौर पर RTSP/HTTP स्ट्रीम देते हैं, USB index नहीं — नीचे दिए Network Camera / RTSP विकल्प का उपयोग करें।

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
RTSP / नेटवर्क कैमरा जोड़ना (CCTV, NVR, DVR, IP कैमरा)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
पहले क्या चाहिए: कैमरे/NVR का लोकल नेटवर्क IP पता, RTSP पोर्ट (डिफ़ॉल्ट 554), स्ट्रीम पथ, और अगर लॉगिन ज़रूरी हो तो username/password।

सामान्य RTSP URL रूप:
  rtsp://USERNAME:PASSWORD@IP_ADDRESS:PORT/STREAM_PATH
  उदाहरण: rtsp://admin:admin123@192.168.1.64:554/Streaming/Channels/101

अपने कैमरे का सही URL कैसे पता करें:
1. कैमरा/NVR/DVR निर्माता की मैनुअल या कॉन्फ़िगरेशन पेज (आमतौर पर डिवाइस का IP ब्राउज़र में खोलकर) जाँचें।
2. सामान्य ब्रांड पैटर्न (अपने मॉडल से पुष्टि करें, firmware अलग हो सकता है):
   • Hikvision / क्लोन    → rtsp://user:pass@IP:554/Streaming/Channels/101 (channel 1, main stream) या /102 (sub stream)
   • Dahua / क्लोन        → rtsp://user:pass@IP:554/cam/realmonitor?channel=1&subtype=0
   • सामान्य ONVIF कैमरे  → rtsp://user:pass@IP:554/onvif1 या कैमरे के web UI में "RTSP URL" फ़ील्ड देखें
3. कैमरे का IP पता पता करें: राउटर की connected-devices लिस्ट या NVR/DVR के नेटवर्क सेटिंग्स मेन्यू में देखें।
4. PECHAAN में जोड़ने से पहले VLC Media Player में URL टेस्ट करें (Media → Open Network Stream) — अगर VLC नहीं चला पाता, तो PECHAAN भी नहीं चला पाएगा; इससे पता चलता है कि समस्या URL/कैमरे में है या PECHAAN में।
5. VLC में स्ट्रीम काम करने की पुष्टि होने के बाद, Camera Controls → Add Camera → Network Camera में वही URL डालें, लेबल दें, और "Add Camera" पर क्लिक करें।

सामान्य RTSP समस्याएं:
समस्या: कैमरा जुड़ गया पर वीडियो नहीं दिखता / टाइमआउट होता है
समाधान:
• वही URL VLC में दोबारा टेस्ट करें — अगर VLC में भी विफल हो, तो समस्या कैमरा/नेटवर्क में है, PECHAAN में नहीं।
• सुनिश्चित करें कि PECHAAN चलाने वाला कंप्यूटर कैमरे के same network/VLAN पर है।
• username/password दोबारा जाँचें — कई कैमरों का default password इंस्टॉलर बदल देते हैं, या बार-बार गलत लॉगिन पर कुछ मिनट के लिए RTSP लॉक हो जाता है।
• कैमरे की sub-stream आज़माएं (आमतौर पर कम resolution, जैसे Hikvision पर channel "102") — कुछ कैमरों की main high-resolution stream कुछ decoder के लिए मुश्किल होती है।
• जाँचें कि कैमरा अपनी अधिकतम एक साथ RTSP कनेक्शन सीमा पर तो नहीं है — टेस्ट करते समय VLC या कोई और viewer बंद करें।

समस्या: वीडियो बहुत लैगी है / बार-बार डिस्कनेक्ट होता है
समाधान:
• जहाँ संभव हो, Wi-Fi की जगह वायर्ड Ethernet कनेक्शन उपयोग करें।
• कैमरे के अपने web UI में resolution/bitrate कम करें, या sub-stream उपयोग करें।
• जाँचें कि कैमरे और PECHAAN कंप्यूटर के बीच का नेटवर्क अन्य भारी ट्रैफ़िक से भरा तो नहीं है।

समस्या: पासवर्ड में special characters URL तोड़ देते हैं
समाधान:
• RTSP URL बनाते समय पासवर्ड के special characters को URL-encode करें (जैसे @ को %40, : को %3A, / को %2F), या पासवर्ड बदल दें।

कैमरा जुड़ जाने और काम करने के बाद, उसका Camera Type — Entry / Exit / Both — सेट करना न भूलें (देखें Camera Controls अनुभाग) — यही सटीक Attendance और Premises ट्रैकिंग चलाता है; "Both" पर छोड़ा गया कैमरा कोई exit सबूत नहीं देता और सरल, कम सटीक लॉजिक पर वापस चला जाता है।`,
    },
  },
]
