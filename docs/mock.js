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
  };
  const LANGUAGES = ["English", "Chinese (Simplified)", "Malay", "Indonesian", "Spanish", "Japanese"];

  const item = (importance, category, title, summary) => ({ kind: "serious", importance, category, title, summary, links: [LINK] });
  const chat = (title, summary) => ({ kind: "casual", importance: "low", category: "Chit-chat", title, summary, links: [LINK] });
  const history = [
    {
      time: at(0, 9, 0).toISOString(), group: "Data Structures Course", n_msgs: 63,
      overview: "The TA posted the Assignment 3 brief and said midterm grades are out; the rest was students discussing problems.",
      items: [
        item("high", "Deadline", "Assignment 3: binary search tree", "Submit on the course site by Dec 15, 23:59, with a test report. Late work loses 10% per day."),
        item("medium", "Grades", "Midterm grades released", "Check them on the course site. Email the TA with questions before Dec 10."),
        item("low", "Resource", "AVL tree visualizer shared by the TA", "Handy for revising rotations; link in the source message."),
        chat("Complaints about Assignment 2", "Several students joked that the last assignment took the whole weekend."),
        chat("Late-night study session", "A few people planned to study together in the library tonight."),
      ],
    },
    {
      time: at(0, 9, 0).toISOString(), group: "Internships & Jobs Board", n_msgs: 214,
      overview: "Two internship openings and one online workshop today; the other 200+ messages were chat and ads.",
      items: [
        item("high", "Job", "Software engineering internship, summer 2027", "Python or Java required. Applications close Dec 20; a member offered referrals, DM them your CV."),
        item("medium", "Event", "Online CV review workshop", "Saturday 8 pm. Register in advance with the form in the source message."),
        item("medium", "Job", "Remote data analyst internship", "3 days a week, paid, SQL and Excel required."),
        chat("Interview stories", "Members swapped stories about awkward online interviews."),
      ],
    },
    {
      time: at(-1, 9, 0).toISOString(), group: "CS Class of 2026", n_msgs: 128,
      overview: "The faculty office posted the final exam timetable and next semester's course registration date, plus a maintenance notice.",
      items: [
        item("high", "Exam", "Final exam timetable released", "Exams run Dec 18 to Dec 29. Rooms are in the PDF attached to the source message."),
        item("high", "To-do", "Course registration opens Dec 12, 10 am", "Popular courses fill up fast, so plan your timetable in advance."),
        item("medium", "Notice", "Registration system maintenance", "Unavailable Dec 9, 00:00 to 06:00."),
        chat("Holiday plans", "People shared where they are going after finals; some are going home, a few are travelling."),
        chat("Memes and stickers", "A run of exam memes after the timetable came out."),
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
      log(`Sending ${withNews.length} group(s) to ILMU (ilmu-mini-v3.3)...`);
      await sleep(2200);
      for (const i of withNews) {
        const g = groups[i];
        if (i === 0) {
          history.unshift({
            time: new Date().toISOString(), group: g.title, n_msgs: 17,
            overview: "An admin announced that tomorrow afternoon's talk is moving online; the rest was small talk.",
            items: [
              item("high", "Notice", "Tomorrow's industry talk moves online", "Same time (3 pm). Meeting link in the source message; attendance is now taken with an online form."),
              chat("Weekend football", "A few classmates organised a casual football game on Sunday."),
            ],
          });
          found += 2;
          log(`  ✓ ${g.title}: 1 serious topic(s) and 1 chit-chat topic(s) sent to Saved Messages`);
        } else {
          history.unshift({
            time: new Date().toISOString(), group: g.title, n_msgs: 41,
            overview: "Mostly greetings and jokes, plus one question about a lost student card.",
            items: [
              item("low", "Q&A", "Lost student card at the library", "Someone found a student card on level 2; the owner can collect it at the front desk."),
              chat("Good-morning messages", "The usual greetings and stickers."),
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
      ok: true, site: { telegram: true, ai: true, model: "ilmu-mini-v3.3", ai_note: "New messages from the groups you pick are sent to ILMU by YTL AI Labs (ilmu-mini-v3.3) to be summarized. ILMU processes data in Malaysia and doesn't use it to train its models." }, login: { stage: "idle" },
      user: {
        name: "Demo User", username: "demo_user", status: "active", running, logs: logs.slice(-150),
        groups: config.groups.length, enabled: config.enabled, daily_time: config.daily_time, timezone: config.timezone,
        next_run: config.enabled && config.groups.length ? next.toISOString() : null,
        last_success: lastSuccess, last_result: "ok", last_message: lastMessage, run_wait: 0,
      },
    };
  }

  const DEMO_ONLY = "This is the online demo, so it can't change real accounts. Open the real app to use your own Telegram.";
  async function handle(path, method, body) {
    if (path === "/api/status") return [200, status()];
    if (path === "/api/history") return [200, { ok: true, history: history.slice(0, 30) }];
    if (path === "/api/dialogs") return [200, { ok: true, max_groups: 8, dialogs: dialogs.map((d) => ({ ...d, selected: config.groups.some((g) => g.id === d.id) })) }];
    if (path === "/api/config" && method === "GET") return [200, { ok: true, config, languages: LANGUAGES, max_groups: 8 }];
    if (path === "/api/config") { Object.assign(config, body); return [200, { ok: true }]; }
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
