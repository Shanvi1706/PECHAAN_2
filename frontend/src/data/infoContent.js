/**
 * Per-page (i) info-button content, bilingual (English / Hindi).
 * Wherever a page is already covered by the full User Guide
 * (guideContent.js), that same {title, content} is reused here — no
 * duplication of that copy. New entries below fill the pages the guide
 * doesn't cover yet (Activity Dashboard, Check In/Out kiosk, System Info).
 */
import { GUIDE_SECTIONS } from './guideContent.js'

const BY_GUIDE_ID = Object.fromEntries(GUIDE_SECTIONS.map(s => [s.id, s]))

const NEW_CONTENT = {
  activity: {
    title: { en: 'Activity Dashboard', hi: 'एक्टिविटी डैशबोर्ड' },
    content: {
      en: `Is each worker working or not working right now, and for how long today — worked out automatically from body posture and movement, not a manual check-in.

LIVE OVERVIEW TAB
• Shows everyone currently tracked on camera, their live state (Working / Not working / Smoking (est.) / Phone (est.)), and today's running totals.
• Lying down is never counted as working. A person who stays still (sitting or standing) for about 15 seconds is marked "not working" until they move again.
• "Smoking (est.)" and "Phone (est.)" are disclosed estimates from a hand-to-mouth gesture or a detected phone/object nearby — not proof, just a flag for a human to review.
• Click any person's card to jump straight to their Daily Review.

DAILY REVIEW TAB
• One card per worker, per day: a colored timeline bar (green = working, red = not working / missing, amber = smoking, purple = phone), a snapshot filmstrip, and the day's totals.
• A "Missing (not detected)" span (red diagonal hatch) means the person was not recognized on any camera for more than 2 minutes — this is different from "not working", which means they were seen but not active.
• Drag across the timeline to mark a span Working or Not working yourself — your call overrides the automatic verdict for that span, in every total and in the exported report.
• Use the "View" time fields to zoom into just part of the day instead of the full 24 hours.
• Download a CSV or PDF report for any worker/day from their card.

This page needs the "Body / Pose Detection" toggle (Settings) turned on for a camera — without it, no working/idle data or snapshots can be captured for that camera, even though face recognition keeps working normally.`,
      hi: `हर कर्मचारी अभी काम कर रहा है या नहीं, और आज कितनी देर से — यह शरीर की मुद्रा (posture) और हलचल से स्वतः तय होता है, किसी मैनुअल चेक-इन से नहीं।

LIVE OVERVIEW टैब
• कैमरे पर अभी ट्रैक हो रहे सभी लोगों की लाइव स्थिति (Working / Not working / Smoking (est.) / Phone (est.)) और आज के कुल समय दिखाता है।
• लेटना (lying down) कभी भी "working" नहीं माना जाता। यदि कोई व्यक्ति लगभग 15 सेकंड तक स्थिर (बैठा/खड़ा) रहता है, तो उसे "not working" चिह्नित किया जाता है, जब तक वह फिर हिले।
• "Smoking (est.)" और "Phone (est.)" खुले तौर पर अनुमान (estimate) हैं — हाथ-से-मुँह की मुद्रा या पास में फ़ोन/वस्तु दिखने पर — यह प्रमाण नहीं, केवल इंसान द्वारा जांचने के लिए एक फ्लैग है।
• किसी व्यक्ति के कार्ड पर क्लिक करके सीधे उसकी Daily Review पर जाएं।

DAILY REVIEW टैब
• हर कर्मचारी, हर दिन के लिए एक कार्ड: एक रंगीन टाइमलाइन बार (हरा = working, लाल = not working/missing, नारंगी = smoking, बैंगनी = phone), स्नैपशॉट फ़िल्मस्ट्रिप, और दिन के कुल आंकड़े।
• "Missing (not detected)" भाग (लाल तिरछी धारियाँ) का मतलब है कि व्यक्ति 2 मिनट से अधिक समय तक किसी भी कैमरे पर पहचाना नहीं गया — यह "not working" से अलग है, जिसका मतलब है कि वह दिखा तो, पर सक्रिय नहीं था।
• टाइमलाइन पर ड्रैग करके खुद किसी हिस्से को Working या Not working चिह्नित करें — आपका निर्णय उस हिस्से के लिए हर टोटल और रिपोर्ट में स्वतः निर्णय को बदल देता है।
• पूरे 24 घंटे के बजाय दिन के किसी एक हिस्से को देखने के लिए "View" समय फ़ील्ड का उपयोग करें।
• किसी भी कर्मचारी/दिन के लिए उसके कार्ड से CSV या PDF रिपोर्ट डाउनलोड करें।

इस पेज के लिए किसी कैमरे पर "Body / Pose Detection" (Settings में) चालू होना ज़रूरी है — इसके बिना उस कैमरे के लिए कोई working/idle डेटा या स्नैपशॉट नहीं बन सकता, भले ही चेहरा-पहचान (face recognition) सामान्य रूप से काम करती रहे।`,
    },
  },
  checkinout: {
    title: { en: 'Check In / Out (Fingerprint)', hi: 'चेक इन / आउट (फ़िंगरप्रिंट)' },
    content: {
      en: `A dedicated kiosk screen for fingerprint-based attendance — separate from the camera/face-recognition attendance system used elsewhere in this app.

HOW IT WORKS
• A worker places their finger on the connected fingerprint reader (Mantra MFS110).
• The system matches the fingerprint against enrolled fingerprints and automatically records a Check In (if they weren't already inside) or a Check Out (if they were).
• Each session shows how long the person has been inside, and the running list on screen shows everyone currently checked in.

WHEN TO USE THIS
• Use this page when you want an explicit, worker-initiated attendance record (a deliberate action at a fixed kiosk/terminal) instead of — or alongside — the passive camera-based detection the rest of the app uses.
• A person must already be registered and have a fingerprint enrolled before they can check in/out here.

This is independent of the Premises page: Premises infers who's inside from camera detections; this page is a direct, fingerprint-confirmed record.`,
      hi: `फ़िंगरप्रिंट-आधारित उपस्थिति के लिए एक समर्पित कियोस्क स्क्रीन — यह इस ऐप में कहीं और उपयोग होने वाले कैमरा/चेहरा-पहचान उपस्थिति सिस्टम से अलग है।

यह कैसे काम करता है
• कर्मचारी अपनी उंगली जुड़े हुए फ़िंगरप्रिंट रीडर (Mantra MFS110) पर रखता है।
• सिस्टम फ़िंगरप्रिंट को पंजीकृत फ़िंगरप्रिंट्स से मिलाता है और स्वतः Check In (यदि वह पहले से अंदर नहीं था) या Check Out (यदि वह अंदर था) दर्ज करता है।
• हर सेशन दिखाता है कि व्यक्ति कितनी देर से अंदर है, और स्क्रीन पर चल रही सूची दिखाती है कि अभी कौन-कौन चेक-इन है।

इसका उपयोग कब करें
• जब आपको ऐप के बाकी हिस्सों में उपयोग होने वाली निष्क्रिय (passive) कैमरा-आधारित पहचान की जगह — या उसके साथ — एक स्पष्ट, कर्मचारी द्वारा शुरू की गई उपस्थिति रिकॉर्ड (एक निश्चित कियोस्क/टर्मिनल पर सोच-समझकर की गई क्रिया) चाहिए।
• यहाँ चेक-इन/आउट करने के लिए व्यक्ति का पहले से पंजीकृत होना और फ़िंगरप्रिंट दर्ज होना ज़रूरी है।

यह Premises पेज से स्वतंत्र है: Premises कैमरा डिटेक्शन से अनुमान लगाता है कि कौन अंदर है; यह पेज एक सीधा, फ़िंगरप्रिंट-पुष्टि रिकॉर्ड है।`,
    },
  },
  sysinfo: {
    title: { en: 'System Info', hi: 'सिस्टम जानकारी' },
    content: {
      en: `A read-only diagnostics page (Superadmin only) showing the health and configuration of the machine this app is running on.

WHAT'S SHOWN
• Hardware: CPU/GPU detected, whether GPU acceleration (CUDA / CoreML) is active, and current resource usage.
• Models: which face-recognition, pose, hand/object, and object-detection models are loaded, and their versions.
• Runtime: Python/library versions, storage usage, and other environment details useful for troubleshooting.

WHO IT'S FOR
This page doesn't change any settings — it's a diagnostic snapshot for confirming the system is running as expected, or for including in a support/troubleshooting report. To change recognition sensitivity, GPU/CPU mode, or feature toggles, use the System Settings page instead.`,
      hi: `यह एक केवल-पढ़ने योग्य (read-only) डायग्नोस्टिक्स पेज है (केवल Superadmin के लिए) जो इस ऐप को चला रही मशीन की स्थिति और कॉन्फ़िगरेशन दिखाता है।

क्या दिखता है
• हार्डवेयर: पहचाना गया CPU/GPU, क्या GPU एक्सेलरेशन (CUDA / CoreML) सक्रिय है, और वर्तमान संसाधन उपयोग।
• मॉडल: कौन-से चेहरा-पहचान, pose, hand/object, और object-detection मॉडल लोड हैं, और उनके संस्करण (versions)।
• रनटाइम: Python/लाइब्रेरी संस्करण, स्टोरेज उपयोग, और समस्या-निवारण (troubleshooting) के लिए उपयोगी अन्य विवरण।

यह किसके लिए है
यह पेज कोई सेटिंग नहीं बदलता — यह केवल यह पुष्टि करने के लिए एक डायग्नोस्टिक स्नैपशॉट है कि सिस्टम अपेक्षा अनुसार चल रहा है, या किसी सपोर्ट/समस्या-निवारण रिपोर्ट में शामिल करने के लिए। पहचान संवेदनशीलता (sensitivity), GPU/CPU मोड, या फ़ीचर टॉगल बदलने के लिए System Settings पेज का उपयोग करें।`,
    },
  },
}

const GUIDE_ID_BY_PAGE_KEY = {
  live: 'live',
  datalog: 'datalog',
  register: 'register',
  persons: 'persons',
  archived: 'archived',
  report: 'attendance',
  premises: 'premises',
  cameras: 'cameras',
  analyze: 'analyze',
  system: 'settings',
}

export const INFO_CONTENT = Object.fromEntries([
  ...Object.entries(GUIDE_ID_BY_PAGE_KEY)
    .filter(([, guideId]) => BY_GUIDE_ID[guideId])
    .map(([pageKey, guideId]) => [pageKey, {
      title: BY_GUIDE_ID[guideId].title,
      content: BY_GUIDE_ID[guideId].content,
    }]),
  ...Object.entries(NEW_CONTENT),
])
