// Online demo: intercepts the interface's calls to the server and answers with sample data
// instead of a real Telegram account and AI. The real app is linked from the banner.
(function () {
  const pad = (n) => String(n).padStart(2, "0");
  const at = (dayOffset, h, m) => { const d = new Date(); d.setDate(d.getDate() + dayOffset); d.setHours(h, m, 0, 0); return d; };
  const LINK = "#demo-link";

  const dialogs = [
    { id: -1001, title: "CS Class of 2026", kind: "Group", unread: 128, selected: true },
    { id: -1002, title: "Data Structures Course", kind: "Group", unread: 46, selected: true },
    { id: -1003, title: "Internships & Jobs Board", kind: "Group", unread: 312, selected: true },
    { id: -1004, title: "Campus Events", kind: "Channel", unread: 5, selected: false },
    { id: -1005, title: "Dorm Block B", kind: "Group", unread: 87, selected: false },
    { id: -1006, title: "AI Study Group", kind: "Group", unread: 540, selected: false },
    { id: -1007, title: "Student Marketplace", kind: "Group", unread: 1203, selected: false },
    { id: -1008, title: "Hackathon Team Finder", kind: "Group", unread: 23, selected: false },
  ];

  const TZ = (() => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"; } catch { return "UTC"; } })();
  const config = {
    groups: dialogs.filter((d) => d.selected).map((d) => ({ id: d.id, title: d.title })),
    interests: "Assignments and exam schedules, announcements from lecturers or admins, deadlines, internships and job openings, anything I need to reply to or act on.",
    daily_time: "09:00",
    enabled: true,
    lookback_hours: 24,
    summary_language: "English",
    timezone: TZ,
    forward_media: true, read_images: true, transcribe_voice: true, weekly_recap: true,
    watch_people: ["TA Lim"], watch_keywords: ["exam", "free food"],
  };
  const LANGUAGES = ["English", "Chinese (Simplified)", "Chinese (Traditional)", "Malay", "Tamil", "Indonesian",
    "Thai", "Vietnamese", "Korean", "Japanese", "Spanish", "French"];

  const item = (importance, category, title, summary) => ({ kind: "serious", importance, category, title, summary, links: [LINK] });
  const chat = (title, summary) => ({ kind: "casual", importance: "low", category: "Chit-chat", title, summary, links: [LINK] });
  const person = (name, n_msgs, media, summary) => ({ name, n_msgs, media, summary, links: [LINK] });
  const hit = (sender, text, reason = "") => ({ sender, text, reason, link: LINK });
  const ev = (title, dayOffset, h, m, place = "") => {
    const s = at(dayOffset, h ?? 0, m ?? 0), all_day = h == null, e = new Date(s.getTime() + (all_day ? 864e5 : 36e5));
    const f = (d) => all_day ? d.toISOString().slice(0, 10).replace(/-/g, "") : d.toISOString().replace(/[-:]|\.\d+/g, "");
    return { title, start: s.toISOString(), end: e.toISOString(), all_day, place, link: LINK, group: "Data Structures Course",
      gcal: "https://calendar.google.com/calendar/render?action=TEMPLATE&text=" + encodeURIComponent(title) + "&dates=" + f(s) + "/" + f(e) };
  };
  const media = (sender, kind) => ({ sender, kind, link: LINK });
  let nextId = 1;
  const history = [
    {
      id: "d" + nextId++, time: at(0, 9, 0).toISOString(), group: "Data Structures Course", n_msgs: 63,
      mentions: [hit("Aisyah", "@you can you share your AVL notes before Friday? 🙏")],
      watch: [hit("TA Lim", "Assignment 3 brief is up, due Dec 15 23:59", "👤 TA Lim"), hit("Hafiz", "free food at the CS lobby after the talk!", "🔎 free food")],
      events: [ev("Assignment 3 due", 8, 23, 59, "Course site"), ev("Midterm grade queries close", 3)],
      people: [person("TA Lim", 6, { file: 2 }, "Posted the **Assignment 3** brief and midterm grades"),
               person("Wei Jie", 21, { photo: 3 }, "Shared his **3 a.m.** commit screenshot"),
               person("Aisyah", 14, { photo: 1, voice: 2 }, "Asked for AVL notes, set up tonight's study session")],
      media: [media("TA Lim", "file"), media("TA Lim", "file"), media("Wei Jie", "photo"), media("Wei Jie", "photo"), media("Wei Jie", "photo"), media("Aisyah", "photo")],
      quote: { name: "Wei Jie", text: "commit message: \"please work\" 🙏", message_id: 0 },
      overview: "Assignment 3 is out and midterm grades are released.",
      items: [
        item("high", "Deadline", "Assignment 3: BST", "Due **Dec 15, 23:59** with a test report; late work loses **10%/day**"),
        item("medium", "Grades", "Midterm grades out", "On the course site; questions to the TA before **Dec 10**"),
        item("low", "Resource", "AVL tree visualizer", "Shared by the TA, good for revising rotations"),
        chat("Assignment 2 complaints", ""),
        chat("Library study session tonight", ""),
      ],
    },
    {
      id: "d" + nextId++, time: at(0, 9, 0).toISOString(), group: "Internships & Jobs Board", n_msgs: 214, vote: "up",
      events: [ev("CV review workshop", 5, 20, 0, "Online")],
      people: [person("Jobs Bot", 120, {}, "Reposted ~40 job ads"),
               person("Daniel", 9, { file: 1 }, "Offers **referrals**, shared a CV template")],
      media: [media("Daniel", "file")],
      overview: "Two internships and a CV workshop; the rest was chat and ads.",
      items: [
        item("high", "Job", "SWE internship, summer 2027", "Python or Java; apply by **Dec 20**, referrals offered via DM"),
        item("medium", "Event", "Online CV review workshop", "**Sat 8 pm**, register with the form first"),
        item("medium", "Job", "Remote data analyst intern", "Paid, 3 days/week, needs **SQL and Excel**"),
        chat("Awkward interview stories", ""),
      ],
    },
    {
      id: "w1", type: "weekly", time: at(-1, 9, 0).toISOString(), range: "last week",
      groups: [{ group: "CS Class of 2026", n: 612, top: [["Wei Jie", 140], ["Aisyah", 98], ["Hafiz", 77]], media: [["Mei Ling", 31]] },
               { group: "Data Structures Course", n: 240, top: [["TA Lim", 41], ["Aisyah", 30], ["Daniel", 22]], media: [] }],
      quotes: [{ group: "CS Class of 2026", name: "Hafiz", text: "I studied so hard I forgot what day it is", link: LINK }],
      hot: [{ group: "CS Class of 2026", title: "Final exam timetable released" }, { group: "Data Structures Course", title: "Assignment 3: binary search tree" }],
    },
    {
      id: "d" + nextId++, time: at(-1, 9, 0).toISOString(), group: "CS Class of 2026", n_msgs: 128,
      overview: "Final exam timetable and course registration date announced.",
      items: [
        item("high", "Exam", "Final exam timetable", "**Dec 18–29**, rooms in the attached PDF"),
        item("high", "To-do", "Course registration", "Opens **Dec 12, 10 am**; popular courses fill fast"),
        item("medium", "Notice", "System maintenance", "Down **Dec 9, 00:00–06:00**"),
        chat("Holiday plans", ""),
        chat("Exam memes", ""),
      ],
    },
  ];

  const stamp = () => { const d = new Date(); return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`; };
  const logs = [`[${stamp()}] Online demo: sample groups and digests, no real account connected`];
  const log = (s) => logs.push(`[${stamp()}] ${s}`);
  let running = false;
  let lastSuccess = at(0, 9, 0).toISOString(), lastMessage = "14 topic(s) sent to your Saved Messages";

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  async function simulateRun() {
    running = true;
    log("===== Digest started (manual) =====");
    const groups = config.groups, withNews = [];
    for (let i = 0; i < groups.length; i++) {
      await sleep(700);
      log(`→ ${groups[i].title}`);
      await sleep(500);
      if (i % 2 === 1) log("  No new messages");
      else { log(`  Read ${i === 0 ? 17 : 41} new messages`); withNews.push(i); }
    }
    let found = 0;
    if (withNews.length) {
      log("  Looking at 2 photo(s)");
      log(`Sending ${withNews.length} group(s) to ILMU (ilmu-glm-5.3)...`);
      await sleep(2200);
      for (const i of withNews) {
        const g = groups[i];
        if (i === 0) {
          history.unshift({
            id: "d" + nextId++, time: new Date().toISOString(), group: g.title, n_msgs: 17,
            mentions: [hit("Hafiz", "@you are you coming to the talk?")],
            people: [person("Admin", 2, {}, "Moved the talk **online**, posted the link"),
                     person("Hafiz", 8, { photo: 2 }, "Organising **Sunday** football")],
            media: [media("Hafiz", "photo"), media("Hafiz", "photo")],
            overview: "Tomorrow's talk moves online; the rest was small talk.",
            items: [
              item("high", "Notice", "Industry talk moves online", "Still **3 pm tomorrow**; attendance by online form"),
              chat("Sunday football", ""),
            ],
          });
          found += 2;
          log(`  ✓ ${g.title}: 1 serious topic(s) and 1 chit-chat topic(s) sent to Saved Messages`);
        } else {
          history.unshift({
            id: "d" + nextId++, time: new Date().toISOString(), group: g.title, n_msgs: 41,
            overview: "Mostly greetings, plus a found student card.",
            items: [
              item("low", "Q&A", "Student card found", "At the library **front desk**, level 2"),
              chat("Good-morning messages", ""),
            ],
          });
          found += 2;
          log(`  ✓ ${g.title}: 1 serious topic(s) and 1 chit-chat topic(s) sent to Saved Messages`);
        }
      }
    }
    lastMessage = `${found} topic(s) sent to your Saved Messages`;
    log(`===== Done: ${lastMessage} =====`);
    lastSuccess = new Date().toISOString();
    running = false;
  }

  function status() {
    const today = at(0, ...config.daily_time.split(":").map(Number));
    const next = new Date(lastSuccess) >= today ? new Date(today.getTime() + 864e5) : today;
    return {
      ok: true, site: { telegram: true, ai: true, model: "ilmu-glm-5.3", languages: LANGUAGES, ai_note: "New messages from the groups you pick are sent to ILMU by YTL AI Labs (ilmu-glm-5.3) to be summarized. ILMU processes data in Malaysia and doesn't use it to train its models." }, login: { stage: "idle" },
      user: {
        name: "Demo User", username: "demo_user", status: "active", running, logs: logs.slice(-150),
        groups: config.groups.length, enabled: config.enabled, daily_time: config.daily_time, timezone: config.timezone,
        summary_language: config.summary_language,
        next_run: config.enabled && config.groups.length ? next.toISOString() : null,
        last_success: lastSuccess, last_result: "ok", last_message: lastMessage, run_wait: 0,
        catchup_choices: [1, 3, 7], upcoming: history.flatMap((h) => h.events || []).filter((e) => new Date(e.end) > new Date())
          .sort((a, b) => a.start.localeCompare(b.start)).slice(0, 10),
      },
    };
  }

  const DEMO_ONLY = "This is the online demo, so it can't change real accounts. Open the real app to use your own Telegram.";
  async function handle(path, method, body) {
    if (path === "/api/status") return [200, status()];
    if (path === "/api/history") return [200, { ok: true, history: history.slice(0, 30) }];
    if (path === "/api/dialogs") return [200, { ok: true, max_groups: 8, dialogs: dialogs.map((d) => ({ ...d, selected: config.groups.some((g) => g.id === d.id) })) }];
    if (path === "/api/config" && method === "GET") return [200, { ok: true, config, languages: LANGUAGES, max_groups: 8 }];
    if (path === "/api/config") {
      for (const k of ["watch_people", "watch_keywords"]) if (typeof body[k] === "string") body[k] = body[k].split(",").map((x) => x.trim()).filter(Boolean);
      Object.assign(config, body); return [200, { ok: true }];
    }
    if (path === "/api/feedback") { const h = history.find((x) => x.id === body.id); if (h) h.vote = body.vote || null; return [200, { ok: true }]; }
    if (path === "/api/ask") {
      await sleep(1500);
      return [200, { ok: true, answer: "Assignment 3 is due Dec 15 at 23:59 on the course site, with a test report. Late work loses 10% per day (TA Lim, Data Structures Course).",
        sources: [{ group: "Data Structures Course", link: LINK }] }];
    }
    if (path === "/api/run") {
      if (running) return [400, { ok: false, error: "A digest is already running, please wait" }];
      if (!config.groups.length) return [400, { ok: false, error: "Pick the groups to monitor under Groups first" }];
      simulateRun();
      return [200, { ok: true }];
    }
    return [400, { ok: false, error: DEMO_ONLY }];
  }

  const realFetch = window.fetch.bind(window);
  window.fetch = async (url, opt = {}) => {
    const path = new URL(url, location.href).pathname.replace(/^.*(?=\/api\/)/, "");
    if (!path.startsWith("/api/")) return realFetch(url, opt);
    const [code, data] = await handle(path, (opt.method || "GET").toUpperCase(), opt.body ? JSON.parse(opt.body) : {});
    await sleep(120);
    return new Response(JSON.stringify(data), { status: code, headers: { "Content-Type": "application/json" } });
  };

  document.addEventListener("click", (e) => {
    const a = e.target.closest && e.target.closest(`a[href="${LINK}"]`);
    if (a) { e.preventDefault(); alert("Demo: in the real app, this jumps straight to the original message in the Telegram group."); }
  });
})();
