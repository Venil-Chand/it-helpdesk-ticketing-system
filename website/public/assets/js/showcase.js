/*
 * The showcase: a simulation of the helpdesk that runs only in this
 * browser. It is NOT the Flask application and makes no network requests.
 * Everything lives in memory and is gone when the page is reloaded.
 *
 * The people and tickets are the fictional data of the application's own
 * public demo (helpdesk/demo_data.py). The rules mirror the application:
 *   - response deadlines by priority (sla.py): Critical 1 h, High 4 h,
 *     Medium 24 h, Low 72 h; "Due soon" in the last 30 minutes;
 *   - only a note from a technician or administrator on someone else's
 *     ticket counts as the first response (sla.is_qualifying_response);
 *   - tickets can be assigned to active technicians and administrators only;
 *   - who is notified, with which subject and text (notifications/events.py
 *     and notifications/render.py), shown in a simulated inbox.
 *
 * All text is inserted with textContent, never as HTML.
 */
(function () {
  "use strict";

  var sim = document.querySelector("[data-sim]");
  if (!sim) return;
  var panel = sim.querySelector("[data-sim-panel]");
  var roleBar = sim.querySelector("[data-sim-roles]");
  var statusRegion = sim.querySelector("[data-sim-status]");
  var site = window.HelpdeskSite;
  if (!panel || !roleBar || !statusRegion || !site) return;

  /* ---------- Rules and fictional data ---------- */

  var MINUTE = 60 * 1000;
  var HOUR = 60 * MINUTE;
  var DAY = 24 * HOUR;
  var SLA_HOURS = { Critical: 1, High: 4, Medium: 24, Low: 72 };
  var DUE_SOON = 30 * MINUTE;
  var PRIORITIES = ["Low", "Medium", "High", "Critical"];
  var STATUSES = ["Open", "In Progress", "Resolved", "Closed"];
  var SLA_ORDER = ["Within SLA", "Due soon", "Overdue", "Met", "Breached"];
  var ROLES = ["user", "technician", "admin"];
  var MAX_TITLE = 200;
  var MAX_TEXT = 10000;
  var EMAIL_DOMAIN = "example.com";
  var ADMIN_ADDRESS = "203.0.113.10";

  var PERSONAS = {
    employee: { user: "jordan.lee", label: "Employee" },
    technician: { user: "sam.tech", label: "Technician" },
    administrator: { user: "demo.admin", label: "Administrator" }
  };
  var ROLE_ORDER = ["employee", "technician", "administrator"];

  // The showcase's own sign-in accounts cannot be changed, so the three
  // role tabs always work
  var PROTECTED = { "jordan.lee": true, "sam.tech": true, "demo.admin": true };

  var ACCOUNTS = [
    ["demo.admin", "admin", true],
    ["sam.tech", "technician", true],
    ["riley.tech", "technician", true],
    ["jordan.lee", "user", true],
    ["priya.patel", "user", true],
    ["mateo.garcia", "user", true],
    ["aroha.ngata", "user", true],
    ["kim.contractor", "technician", false]
  ];

  function minutes(n) { return n * MINUTE; }
  function hours(n) { return n * HOUR; }
  function days(n) { return n * DAY; }

  // [time after the ticket was raised, who, "assign" | "status" | "note", value]
  var STORIES = [
    {
      title: "VPN disconnects every 20 minutes when working from home",
      description: "Since Monday my VPN connection drops roughly every 20 minutes and I have to sign in again. It happens on my home Wi-Fi and on my phone's hotspot. Laptop asset tag: KX-0412.",
      priority: "High", requester: "jordan.lee", age: hours(3),
      events: [
        [minutes(10), "demo.admin", "assign", "sam.tech"],
        [minutes(25), "sam.tech", "status", "In Progress"],
        [minutes(26), "sam.tech", "note", "Thanks Jordan. I can see the session time-outs on the VPN gateway. Which VPN client version do you have (Help > About)?"],
        [minutes(70), "jordan.lee", "note", "It says 5.2.1."],
        [minutes(100), "sam.tech", "note", "That version has a known keep-alive problem. I have pushed 5.3.0 to your laptop. Please restart when convenient and tell me if it still drops."]
      ]
    },
    {
      title: "Laptop will not start after last night's update",
      description: "My laptop shows a blue screen saying INACCESSIBLE_BOOT_DEVICE and restarts. I have a client presentation at 2 pm and my slides are on it.",
      priority: "Critical", requester: "mateo.garcia", age: minutes(40), events: []
    },
    {
      title: "Access to the Finance shared drive",
      description: "I have moved to the budgeting project and need read access to the Finance shared drive. My manager Priya has approved it.",
      priority: "Low", requester: "jordan.lee", age: days(6),
      events: [
        [hours(3), "demo.admin", "assign", "riley.tech"],
        [hours(3) + minutes(5), "riley.tech", "status", "In Progress"],
        [hours(3) + minutes(6), "riley.tech", "note", "Approval confirmed. I have added you to the Finance-Read group; it can take up to an hour to appear."],
        [hours(5), "riley.tech", "note", "Checked with you by phone: the F: drive is visible and opens correctly."],
        [hours(5) + minutes(1), "riley.tech", "status", "Resolved"]
      ]
    },
    {
      title: "Level 2 printer shows as offline",
      description: "The printer near the level 2 kitchen shows 'Offline' for everyone. Turning it off and on again did not help.",
      priority: "Medium", requester: "priya.patel", age: hours(30), events: []
    },
    {
      title: "Laptop set-up for a new starter in the Design team",
      description: "We have a new designer starting next Monday. They need a laptop with Outlook, Teams and the design software.",
      priority: "Medium", requester: "priya.patel", age: days(2),
      events: [
        [hours(2), "demo.admin", "assign", "sam.tech"],
        [hours(2) + minutes(2), "sam.tech", "status", "In Progress"],
        [hours(2) + minutes(3), "sam.tech", "note", "Laptop imaged and enrolled. Could you confirm the start time so the accounts are ready on the day?"],
        [hours(5), "priya.patel", "note", "Monday, 9 am. Thank you!"]
      ]
    },
    {
      title: "Outlook keeps asking for my password",
      description: "Every few minutes Outlook pops up a sign-in window. I type my password and it comes back again.",
      priority: "High", requester: "mateo.garcia", age: hours(6),
      events: [[hours(1), "demo.admin", "assign", "riley.tech"]]
    },
    {
      title: "Suspicious email asking me to confirm payroll details",
      description: "I received an email that looks like it is from Payroll asking me to 'confirm my bank details' through a link. It does not look right.",
      priority: "Critical", requester: "aroha.ngata", age: hours(26),
      events: [
        [minutes(8), "sam.tech", "assign", "sam.tech"],
        [minutes(8), "sam.tech", "status", "In Progress"],
        [minutes(12), "sam.tech", "note", "Thank you for reporting this. It is a phishing email; please do not click the link. Did you enter any details?"],
        [minutes(20), "aroha.ngata", "note", "No, I only opened the email."],
        [minutes(45), "sam.tech", "note", "Good. I have blocked the sender's domain and removed the email from every mailbox. Nothing else to do."],
        [minutes(46), "sam.tech", "status", "Resolved"]
      ]
    },
    {
      title: "Teams does not detect my camera",
      description: "In Teams meetings the camera button is greyed out and says no camera was found.",
      priority: "Low", requester: "jordan.lee", age: days(12),
      events: [
        [hours(4), "demo.admin", "assign", "riley.tech"],
        [hours(4) + minutes(10), "riley.tech", "note", "The camera privacy switch (F8 on this model) was on. After turning it off, Teams finds the camera."],
        [hours(4) + minutes(11), "riley.tech", "status", "Resolved"],
        [days(3), "demo.admin", "status", "Closed"]
      ]
    },
    {
      title: "Wi-Fi very slow in Meeting Room B",
      description: "Video calls in Meeting Room B keep freezing. Other rooms are fine.",
      priority: "Medium", requester: "aroha.ngata", age: hours(8),
      events: [
        [hours(1), "demo.admin", "assign", "riley.tech"],
        [hours(1) + minutes(5), "riley.tech", "status", "In Progress"],
        [hours(1) + minutes(6), "riley.tech", "note", "A survey shows the Room B access point is overloaded and on old firmware. Update booked for tonight, after hours."]
      ]
    },
    {
      title: "Please install Adobe Acrobat Pro",
      description: "I need to edit and sign PDF contracts. My manager has approved the licence.",
      priority: "Low", requester: "mateo.garcia", age: hours(20), events: []
    },
    {
      title: "Second monitor flickering",
      description: "My second monitor flickers every few seconds, which gives me a headache by the afternoon.",
      priority: "Medium", requester: "jordan.lee", age: days(3),
      events: [
        [hours(30), "demo.admin", "assign", "sam.tech"],
        [hours(30) + minutes(5), "sam.tech", "note", "Sorry for the wait. I replaced the DisplayPort cable at your desk and the flickering has stopped."],
        [hours(30) + minutes(6), "sam.tech", "status", "Resolved"]
      ]
    },
    {
      title: "Server room temperature alarm",
      description: "The temperature sensor in the server room reported 31 degrees at 7:40 am. Raising this so it is tracked.",
      priority: "High", requester: "sam.tech", age: hours(2),
      events: [
        [minutes(5), "sam.tech", "assign", "demo.admin"],
        [minutes(15), "demo.admin", "status", "In Progress"],
        [minutes(16), "demo.admin", "note", "Facilities confirmed the air-conditioning unit tripped. Portable cooling is in place and the contractor is booked for 3 pm."]
      ]
    },
    {
      title: "Locked out of the expenses system",
      description: "I typed the wrong password too many times and now the expenses system says my account is locked.",
      priority: "High", requester: "priya.patel", age: days(20),
      events: [
        [minutes(10), "demo.admin", "assign", "kim.contractor"],
        [minutes(40), "demo.admin", "assign", "sam.tech"],
        [minutes(42), "sam.tech", "note", "Your account is unlocked. You will be asked to choose a new password the next time you sign in."],
        [minutes(43), "sam.tech", "status", "Resolved"],
        [days(2), "demo.admin", "status", "Closed"]
      ]
    },
    {
      title: "Docking station does not charge my laptop",
      description: "Since this morning the laptop runs on battery when it is in the docking station at hot desk 14.",
      priority: "Low", requester: "aroha.ngata", age: minutes(50), events: []
    }
  ];

  // [age, who, action, account, change, from]; addresses are from the
  // documentation ranges of RFC 5737
  var AUDIT = [
    [days(30), "setup_accounts.py", "Account created", "demo.admin", "admin", ""],
    [days(29), "demo.admin", "Account created", "sam.tech", "technician", ADMIN_ADDRESS],
    [days(29), "demo.admin", "Account created", "riley.tech", "user", ADMIN_ADDRESS],
    [days(29), "demo.admin", "Account created", "jordan.lee", "user", ADMIN_ADDRESS],
    [days(29), "demo.admin", "Account created", "priya.patel", "user", ADMIN_ADDRESS],
    [days(28), "demo.admin", "Account created", "mateo.garcia", "user", ADMIN_ADDRESS],
    [days(28), "demo.admin", "Account created", "aroha.ngata", "user", ADMIN_ADDRESS],
    [days(25), "demo.admin", "Account created", "kim.contractor", "technician", ADMIN_ADDRESS],
    [days(14), "demo.admin", "Role changed", "riley.tech", "user → technician", ADMIN_ADDRESS],
    [days(5), "demo.admin", "Account deactivated", "kim.contractor", "", ADMIN_ADDRESS],
    [hours(5), "anonymous", "Sign-in failed", "jordan.lee", "wrong password", "198.51.100.23"],
    [hours(5) - minutes(1), "jordan.lee", "Signed in", "jordan.lee", "", "198.51.100.23"],
    [hours(4), "sam.tech", "Signed in", "sam.tech", "", "203.0.113.25"],
    [hours(3), "demo.admin", "Signed in", "demo.admin", "", ADMIN_ADDRESS]
  ];

  var SIGN_IN_ACTIONS = { "Signed in": true, "Sign-in failed": true };

  // notifications/render.py
  var SUBJECTS = {
    ticket_created: "Ticket #{id} created",
    ticket_assigned: "Ticket #{id} assigned to you",
    ticket_unassigned: "Ticket #{id} no longer assigned to you",
    staff_comment: "New reply from support on ticket #{id}",
    requester_comment: "Requester replied on ticket #{id}",
    ticket_resolved: "Ticket #{id} resolved",
    ticket_closed: "Ticket #{id} closed",
    role_changed: "Your helpdesk access level changed",
    account_reactivated: "Your helpdesk account was reactivated"
  };
  var GENERAL_FOOTER = "This is an automated message from the IT Helpdesk. Do not reply with passwords or other secrets.";
  var SECURITY_FOOTER = "If you did not expect this change, contact IT support immediately through a channel you trust. The helpdesk will never ask for your password by email.";

  /* ---------- State ---------- */

  var state = null;
  var ui = null;

  function now() {
    return Date.now() + state.offset;
  }

  function reset() {
    var epoch = Date.now();
    state = {
      offset: 0,
      accounts: {},
      tickets: [],
      mail: [],
      audit: [],
      seen: {},
      nextTicket: 1,
      nextMail: 1
    };
    ACCOUNTS.forEach(function (row) {
      state.accounts[row[0]] = { username: row[0], role: row[1], active: row[2] };
    });
    AUDIT.forEach(function (row) {
      state.audit.push({
        at: epoch - row[0], actor: row[1], action: row[2],
        target: row[3], change: row[4], from: row[5]
      });
    });
    STORIES.slice()
      .sort(function (a, b) { return b.age - a.age; })
      .forEach(function (story) {
        var created = epoch - story.age;
        var ticket = createTicket(story.requester, story.title,
                                  story.description, story.priority, created);
        story.events.forEach(function (event) {
          var at = created + event[0];
          if (event[2] === "assign") assignTicket(ticket, event[1], event[3], at);
          else if (event[2] === "status") setStatus(ticket, event[1], event[3], at);
          else addNote(ticket, event[1], event[3], at);
        });
      });
    // Messages from before the visit count as already read
    Object.keys(state.accounts).forEach(function (name) {
      state.seen[name] = state.nextMail - 1;
    });
    ui = freshView("employee");
  }

  function freshView(role) {
    return {
      role: role, view: "list", ticketId: null,
      status: "All", sla: null, auditKind: "all",
      flash: null, errors: null, draft: null
    };
  }

  function account(name) {
    return state.accounts[name] || null;
  }

  function isStaff(name) {
    var acc = account(name);
    return !!acc && (acc.role === "technician" || acc.role === "admin");
  }

  function roleWord(name) {
    var acc = account(name);
    if (!acc) return "";
    if (acc.role === "admin") return "Administrator ";
    if (acc.role === "technician") return "Technician ";
    return "";
  }

  function me() {
    return PERSONAS[ui.role].user;
  }

  function canSee(ticket, name) {
    return isStaff(name) || ticket.requester === name;
  }

  function findTicket(id) {
    for (var i = 0; i < state.tickets.length; i += 1) {
      if (state.tickets[i].id === id) return state.tickets[i];
    }
    return null;
  }

  /* ---------- Notifications (notifications/events.py) ---------- */

  function Recipients() {
    this.items = [];
    this.names = {};
  }

  Recipients.prototype.add = function (name, reason, event, unless, staffOnly) {
    if (!name || name === unless || this.names[name]) return;
    var acc = account(name);
    if (!acc || !acc.active) return;
    if (staffOnly && !isStaff(name)) return;
    this.names[name] = true;
    this.items.push({ name: name, reason: reason, event: event });
  };

  function bodyLines(event, reason, p) {
    var ticket = "ticket #" + p.id;
    switch (event) {
      case "ticket_created":
        if (reason === "requester") {
          return ["Your request was received as " + ticket + " (priority " + p.priority + ").",
                  "Support staff will reply on the ticket page."];
        }
        return ["A new " + ticket + " was submitted by " + p.actor + " (priority " + p.priority + ")."];
      case "ticket_assigned":
        return [p.actor + " assigned " + ticket + " to you (priority " + p.priority + ")."];
      case "ticket_unassigned":
        return [p.actor + " changed the assignment of " + ticket + "; it is no longer assigned to you."];
      case "staff_comment":
        if (reason === "requester") return ["Support staff member " + p.actor + " replied on your " + ticket + "."];
        return [p.actor + " added a note to " + ticket + ", which is assigned to you."];
      case "requester_comment":
        return ["The requester, " + p.actor + ", replied on " + ticket + ", which is assigned to you."];
      case "ticket_resolved":
      case "ticket_closed":
        return [p.actor + " changed the status of your " + ticket + " from " + p.oldStatus + " to " + p.newStatus + "."];
      case "role_changed":
        return ["Your helpdesk access level was changed by an administrator from " + p.oldRole + " to " + p.newRole + "."];
      case "account_reactivated":
        return ["Your helpdesk account was reactivated by an administrator. You can sign in again."];
      default:
        return [];
    }
  }

  function queue(recipients, payload, at) {
    recipients.items.forEach(function (item) {
      var lines = ["Hello " + item.name + ",", ""].concat(bodyLines(item.event, item.reason, payload));
      lines.push("");
      if (payload.id) {
        lines.push("Sign in to the IT Helpdesk to view ticket #" + payload.id + ".", "", GENERAL_FOOTER);
      } else {
        lines.push(SECURITY_FOOTER);
      }
      state.mail.push({
        id: state.nextMail++,
        to: item.name,
        at: at,
        subject: "[IT Helpdesk] [SIMULATED] " + SUBJECTS[item.event].replace("{id}", payload.id || ""),
        lines: lines,
        ticketId: payload.id || null
      });
    });
    return recipients.items.length;
  }

  /* ---------- Ticket operations ---------- */

  function createTicket(requester, title, description, priority, at) {
    var ticket = {
      id: state.nextTicket++, title: title, description: description,
      priority: priority, status: "Open", requester: requester,
      assignee: null, created: at, updated: at,
      deadline: at + SLA_HOURS[priority] * HOUR, firstResponse: null,
      notes: [], history: []
    };
    state.tickets.push(ticket);
    ticket.history.push({ at: at, text: requester + " created this ticket." });

    var recipients = new Recipients();
    recipients.add(requester, "requester", "ticket_created");
    Object.keys(state.accounts).forEach(function (name) {
      if (isStaff(name)) recipients.add(name, "staff", "ticket_created", requester);
    });
    queue(recipients, { id: ticket.id, priority: priority, actor: requester }, at);
    return ticket;
  }

  function assignTicket(ticket, actor, assignee, at) {
    var previous = ticket.assignee;
    if (previous === assignee) return 0;
    ticket.assignee = assignee;
    ticket.updated = at;
    var recipients = new Recipients();
    var who = roleWord(actor) + actor;
    if (!previous) {
      ticket.history.push({ at: at, text: who + " assigned this ticket to " + assignee + "." });
    } else if (!assignee) {
      ticket.history.push({ at: at, text: who + " removed the assignment to " + previous + "." });
    } else {
      ticket.history.push({ at: at, text: who + " reassigned this ticket from " + previous + " to " + assignee + "." });
    }
    if (assignee) recipients.add(assignee, "assignee", "ticket_assigned", actor, true);
    if (previous) recipients.add(previous, "previous_assignee", "ticket_unassigned", actor, true);
    return queue(recipients, { id: ticket.id, priority: ticket.priority, actor: actor }, at);
  }

  function setStatus(ticket, actor, status, at) {
    var previous = ticket.status;
    if (previous === status) return 0;
    ticket.status = status;
    ticket.updated = at;
    ticket.history.push({
      at: at,
      text: roleWord(actor) + actor + " changed the status from " + previous + " to " + status + "."
    });
    var recipients = new Recipients();
    if (status === "Resolved") recipients.add(ticket.requester, "requester", "ticket_resolved", actor);
    if (status === "Closed") recipients.add(ticket.requester, "requester", "ticket_closed", actor);
    return queue(recipients, {
      id: ticket.id, priority: ticket.priority, actor: actor,
      oldStatus: previous, newStatus: status
    }, at);
  }

  function addNote(ticket, author, text, at) {
    ticket.notes.push({ author: author, text: text, at: at });
    ticket.updated = at;
    ticket.history.push({ at: at, text: roleWord(author) + author + " added a note." });

    // sla.is_qualifying_response: staff, on someone else's ticket
    var stopsClock = isStaff(author) && author !== ticket.requester && ticket.firstResponse === null;
    if (stopsClock) ticket.firstResponse = at;

    var recipients = new Recipients();
    if (author === ticket.requester) {
      recipients.add(ticket.assignee, "assignee", "requester_comment", author, true);
    } else if (isStaff(author)) {
      recipients.add(ticket.requester, "requester", "staff_comment", author);
      recipients.add(ticket.assignee, "assignee", "staff_comment", author, true);
    }
    var sent = queue(recipients, { id: ticket.id, priority: ticket.priority, actor: author }, at);
    return { sent: sent, stopsClock: stopsClock };
  }

  /* ---------- SLA (sla.assess_response_sla) ---------- */

  function slaStatus(ticket, at) {
    if (ticket.firstResponse !== null) {
      return ticket.firstResponse <= ticket.deadline ? "Met" : "Breached";
    }
    if (at >= ticket.deadline) return "Overdue";
    if (ticket.deadline - at <= DUE_SOON) return "Due soon";
    return "Within SLA";
  }

  /* ---------- Formatting ---------- */

  function stamp(ms) {
    return new Date(ms).toISOString().slice(0, 16).replace("T", " ") + " UTC";
  }

  function duration(ms) {
    var total = Math.max(1, Math.round(Math.abs(ms) / MINUTE));
    if (total < 60) return total + " min";
    var h = Math.floor(total / 60);
    var rest = total % 60;
    if (h < 48) return h + " h" + (rest ? " " + rest + " min" : "");
    return Math.round(h / 24) + " days";
  }

  function slaDetail(ticket, at) {
    var status = slaStatus(ticket, at);
    if (status === "Met" || status === "Breached") {
      return "First response " + stamp(ticket.firstResponse);
    }
    if (status === "Overdue") {
      return "Due " + stamp(ticket.deadline) + ", " + duration(at - ticket.deadline) + " ago";
    }
    return "Due " + stamp(ticket.deadline) + ", in " + duration(ticket.deadline - at);
  }

  var PRIORITY_CLASS = { Low: "pri-low", Medium: "pri-medium", High: "pri-high", Critical: "pri-critical" };
  var STATUS_CLASS = { "Open": "st-open", "In Progress": "st-progress", "Resolved": "st-resolved", "Closed": "st-closed" };
  var SLA_CLASS = {
    "Within SLA": "sla-within", "Due soon": "sla-due-soon", "Overdue": "sla-overdue",
    "Met": "sla-met", "Breached": "sla-breached"
  };

  /* ---------- DOM helpers (text only, never HTML) ---------- */

  function h(tag, attrs) {
    var el = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (key) {
        var value = attrs[key];
        if (value === null || value === undefined || value === false) return;
        if (key === "class") el.className = value;
        else if (key === "text") el.textContent = value;
        else if (key.slice(0, 2) === "on") el.addEventListener(key.slice(2), value);
        else el.setAttribute(key, value === true ? "" : String(value));
      });
    }
    for (var i = 2; i < arguments.length; i += 1) appendChild(el, arguments[i]);
    return el;
  }

  function appendChild(el, child) {
    if (child === null || child === undefined || child === false) return;
    if (Array.isArray(child)) {
      child.forEach(function (c) { appendChild(el, c); });
      return;
    }
    el.appendChild(child instanceof Node ? child : document.createTextNode(String(child)));
  }

  function badge(text, cls) {
    return h("span", { class: "badge " + cls, text: text });
  }

  function announce(message) {
    statusRegion.textContent = "";
    window.setTimeout(function () { statusRegion.textContent = message; }, 60);
  }

  function plural(n, one, many) {
    return n + " " + (n === 1 ? one : many);
  }

  // Show a message above the view, move focus, and tell screen readers
  function notify(message, focusKey) {
    ui.flash = message;
    render(focusKey);
    announce(message);
  }

  /* ---------- Rendering ---------- */

  function go(view, extra, focusKey) {
    ui.view = view;
    ui.errors = null;
    ui.draft = null;
    if (extra) Object.keys(extra).forEach(function (k) { ui[k] = extra[k]; });
    render(focusKey || "heading");
  }

  function render(focusKey) {
    var flash = ui.flash;
    ui.flash = null;
    sim.setAttribute("data-active-role", ui.role);
    panel.textContent = "";
    panel.appendChild(appBar());
    panel.appendChild(appNav());
    var body = h("div", { class: "app-body" });
    if (flash) body.appendChild(h("p", { class: "flash", text: flash }));
    var view = VIEWS[ui.view] || VIEWS.list;
    body.appendChild(view());
    panel.appendChild(body);
    if (focusKey) {
      var target = panel.querySelector('[data-focus="' + focusKey + '"]');
      if (target) target.focus();
    }
  }

  function appBar() {
    var name = me();
    var acc = account(name);
    return h("div", { class: "app-bar" },
      h("p", { class: "app-identity" }, "Signed in as ", h("strong", { text: name }),
        ", " + PERSONAS[ui.role].label.toLowerCase() + " (role " + acc.role + ")"),
      h("p", { class: "app-clock" }, "Simulated time ", stamp(now())),
      h("div", { class: "app-tools" },
        h("button", {
          type: "button", class: "btn", "data-focus": "clock",
          onclick: moveClock, text: "Move the clock 30 minutes"
        }),
        h("button", {
          type: "button", class: "btn", "data-focus": "reset",
          onclick: function () {
            var role = ui.role;
            reset();
            ui = freshView(role);
            notify("The simulation was reset to its starting tickets.", "reset");
          },
          text: "Reset"
        })
      )
    );
  }

  function appNav() {
    var name = me();
    var unseen = state.mail.filter(function (m) {
      return m.to === name && m.id > state.seen[name];
    }).length;
    var items = [
      ["list", "Dashboard"],
      ["new", "New ticket"],
      ["inbox", "Inbox"]
    ];
    if (account(name).role === "admin") {
      items.push(["users", "Users"], ["audit", "Audit log"]);
    }
    var nav = h("nav", { class: "app-nav", "aria-label": "Helpdesk" });
    items.forEach(function (item) {
      var current = ui.view === item[0] || (item[0] === "list" && ui.view === "ticket");
      var button = h("button", {
        type: "button",
        "aria-current": current ? "page" : null,
        "data-focus": "nav-" + item[0],
        onclick: function () { go(item[0], { ticketId: null }); }
      }, item[1]);
      if (item[0] === "inbox" && unseen > 0) {
        button.appendChild(h("span", { class: "count", text: String(unseen) }));
        button.appendChild(h("span", { class: "visually-hidden", text: " " + plural(unseen, "new message", "new messages") }));
      }
      nav.appendChild(button);
    });
    return nav;
  }

  function viewHeading(text) {
    return h("h3", { tabindex: "-1", "data-focus": "heading", text: text });
  }

  /* List of tickets (the dashboard) */

  function viewList() {
    var name = me();
    var staff = isStaff(name);
    var at = now();
    var visible = state.tickets.filter(function (t) { return canSee(t, name); });
    var counts = {};
    SLA_ORDER.forEach(function (s) { counts[s] = 0; });
    visible.forEach(function (t) { counts[slaStatus(t, at)] += 1; });

    var shown = visible.filter(function (t) {
      if (ui.status !== "All" && t.status !== ui.status) return false;
      if (ui.sla && slaStatus(t, at) !== ui.sla) return false;
      return true;
    }).sort(function (a, b) { return b.created - a.created; });

    var wrap = h("div");
    wrap.appendChild(h("div", { class: "view-head" },
      viewHeading(staff ? "All tickets" : "My tickets"),
      h("button", {
        type: "button", class: "btn btn-primary", "data-focus": "new-from-list",
        onclick: function () { go("new"); }, text: "New ticket"
      })
    ));

    var chips = h("ul", { class: "chips", "aria-label": "Filter by response SLA" });
    SLA_ORDER.forEach(function (s) {
      chips.appendChild(h("li", null, h("button", {
        type: "button", class: "chip", "aria-pressed": ui.sla === s ? "true" : "false",
        "data-focus": "chip-" + s,
        onclick: function () {
          ui.sla = ui.sla === s ? null : s;
          render("chip-" + s);
        }
      }, badge(s, SLA_CLASS[s]), h("span", { class: "chip-count", text: String(counts[s]) }))));
    });
    wrap.appendChild(chips);

    var select = h("select", {
      id: "sim-status-filter", "data-focus": "status-filter",
      onchange: function (event) {
        ui.status = event.target.value;
        render("status-filter");
      }
    });
    ["All"].concat(STATUSES).forEach(function (s) {
      var option = h("option", { value: s, text: s === "All" ? "All statuses" : s });
      if (s === ui.status) option.selected = true;
      select.appendChild(option);
    });
    wrap.appendChild(h("div", { class: "filters" },
      h("div", { class: "field" }, h("label", { for: "sim-status-filter", text: "Status" }), select),
      h("p", { class: "hint", text: "Showing " + shown.length + " of " + plural(visible.length, "ticket", "tickets") + "." })
    ));

    if (shown.length === 0) {
      wrap.appendChild(h("div", { class: "empty" },
        h("p", { text: "No tickets match these filters." }),
        h("button", {
          type: "button", class: "btn", "data-focus": "clear-filters",
          onclick: function () { ui.status = "All"; ui.sla = null; render("status-filter"); },
          text: "Show all tickets"
        })
      ));
      return wrap;
    }

    var list = h("ol", { class: "ticket-list" });
    shown.forEach(function (t) {
      var sla = slaStatus(t, at);
      var meta = h("p", { class: "t-meta" },
        badge(t.priority, PRIORITY_CLASS[t.priority]),
        badge(t.status, STATUS_CLASS[t.status]),
        badge(sla, SLA_CLASS[sla]),
        h("span", { text: slaDetail(t, at) }),
        h("span", { text: t.assignee ? "Assigned to " + t.assignee : "Not assigned" }),
        staff ? h("span", { text: "Raised by " + t.requester }) : null
      );
      list.appendChild(h("li", { class: "t-row" },
        h("button", {
          type: "button", class: "t-open", "data-focus": "open-" + t.id,
          onclick: function () { go("ticket", { ticketId: t.id }); }
        }, h("span", { class: "t-id", text: "#" + t.id }), " ", t.title),
        meta
      ));
    });
    wrap.appendChild(list);
    return wrap;
  }

  /* One ticket */

  function viewTicket() {
    var name = me();
    var ticket = findTicket(ui.ticketId);
    if (!ticket || !canSee(ticket, name)) {
      return h("div", null,
        viewHeading("Ticket not found"),
        h("p", { text: "This ticket does not exist, or it belongs to someone else." }),
        h("button", { type: "button", class: "btn", onclick: function () { go("list"); }, text: "Back to the dashboard" })
      );
    }
    var at = now();
    var staff = isStaff(name);
    var sla = slaStatus(ticket, at);
    var errors = ui.errors || {};
    var wrap = h("div");

    wrap.appendChild(h("button", {
      type: "button", class: "btn back", "data-focus": "back",
      onclick: function () { go("list", null, "open-" + ticket.id); },
      text: "Back to the dashboard"
    }));
    wrap.appendChild(h("div", { class: "view-head" },
      viewHeading("#" + ticket.id + " " + ticket.title)
    ));
    wrap.appendChild(h("p", { class: "raised", text: "Raised by " + ticket.requester + " on " + stamp(ticket.created) }));

    var facts = h("dl", { class: "facts-list" },
      h("div", null, h("dt", { text: "Priority" }), h("dd", null, badge(ticket.priority, PRIORITY_CLASS[ticket.priority]))),
      h("div", null, h("dt", { text: "Status" }), h("dd", null, badge(ticket.status, STATUS_CLASS[ticket.status]))),
      h("div", null, h("dt", { text: "Response SLA" }), h("dd", null,
        badge(sla, SLA_CLASS[sla]),
        h("span", { class: "sub", text: "Due " + stamp(ticket.deadline) }),
        ticket.firstResponse !== null ? h("span", { class: "sub", text: "First response " + stamp(ticket.firstResponse) }) : null
      )),
      h("div", null, h("dt", { text: "Assigned to" }), h("dd", { text: ticket.assignee || "Not assigned" })),
      h("div", null, h("dt", { text: "Last updated" }), h("dd", { text: stamp(ticket.updated) }))
    );

    var left = h("div", null, h("div", { class: "box" }, facts));
    if (staff) left.appendChild(updateForm(ticket));

    var notes = h("div", { class: "box" }, h("h4", { text: "Notes (" + ticket.notes.length + ")" }));
    if (ticket.notes.length === 0) {
      notes.appendChild(h("p", { class: "hint", text: "No notes yet." }));
    } else {
      var list = h("ol", { class: "notes" });
      ticket.notes.forEach(function (n) {
        list.appendChild(h("li", null,
          h("p", { class: "note-head" }, h("span", { class: "note-author", text: n.author }), h("span", { class: "when", text: stamp(n.at) })),
          h("p", { class: "note-text", text: n.text })
        ));
      });
      notes.appendChild(list);
    }

    var textarea = h("textarea", {
      id: "sim-note", maxlength: String(MAX_TEXT), rows: "3",
      "aria-describedby": errors.note ? "sim-note-error sim-note-hint" : "sim-note-hint",
      "aria-invalid": errors.note ? "true" : null,
      "data-focus": "note-text"
    });
    if (ui.draft && typeof ui.draft.note === "string") textarea.value = ui.draft.note;
    var noteForm = h("form", {
      class: "box", novalidate: true,
      onsubmit: function (event) {
        event.preventDefault();
        submitNote(ticket, textarea.value);
      }
    },
      h("div", { class: "field" },
        h("label", { for: "sim-note", text: "Add a note" }),
        h("p", { class: "hint", id: "sim-note-hint", text: "The requester and support staff can read it." }),
        errors.note ? h("p", { class: "error", id: "sim-note-error", text: errors.note }) : null,
        textarea
      ),
      h("button", { type: "submit", class: "btn btn-primary", "data-focus": "add-note", text: "Add note" })
    );

    var history = h("ol", { class: "history" });
    ticket.history.slice().reverse().forEach(function (entry) {
      history.appendChild(h("li", null, h("span", { text: entry.text }), h("span", { class: "when", text: stamp(entry.at) })));
    });

    var right = h("div", null,
      h("div", { class: "box" }, h("h4", { text: "Description" }), h("p", { class: "description", text: ticket.description })),
      notes,
      noteForm,
      h("div", { class: "box" }, h("h4", { text: "Activity history (" + ticket.history.length + ")" }), history)
    );

    wrap.appendChild(h("div", { class: "detail" }, left, right));
    return wrap;
  }

  function updateForm(ticket) {
    var status = h("select", { id: "sim-update-status", "data-focus": "update-status" });
    STATUSES.forEach(function (s) {
      var option = h("option", { value: s, text: s });
      if (s === ticket.status) option.selected = true;
      status.appendChild(option);
    });
    var assignee = h("select", { id: "sim-update-assignee" });
    var none = h("option", { value: "", text: "Not assigned" });
    if (!ticket.assignee) none.selected = true;
    assignee.appendChild(none);
    Object.keys(state.accounts).forEach(function (name) {
      var acc = state.accounts[name];
      // The server only accepts active technicians and administrators
      if (!acc.active || !isStaff(name)) return;
      var option = h("option", { value: name, text: name });
      if (name === ticket.assignee) option.selected = true;
      assignee.appendChild(option);
    });
    // Keep them selected; otherwise saving a status change would unassign the ticket
    var stale = ticket.assignee && !(isStaff(ticket.assignee) && account(ticket.assignee).active);
    if (stale) {
      var current = h("option", { value: ticket.assignee, text: ticket.assignee + " (current, no longer eligible)", disabled: true });
      current.selected = true;
      assignee.appendChild(current);
    }
    return h("form", {
      class: "box", novalidate: true,
      onsubmit: function (event) {
        event.preventDefault();
        saveChanges(ticket, status.value, assignee.value || null);
      }
    },
      h("h4", { text: "Update ticket" }),
      h("div", { class: "field" }, h("label", { for: "sim-update-status", text: "Status" }), status),
      h("div", { class: "field" }, h("label", { for: "sim-update-assignee", text: "Assign to" }), assignee,
        stale ? h("p", { class: "hint", text: "The current assignee can no longer receive tickets. Choose someone else." }) : null),
      h("button", { type: "submit", class: "btn btn-primary", "data-focus": "save-changes", text: "Save changes" })
    );
  }

  function saveChanges(ticket, status, assignee) {
    var actor = me();
    var at = now();
    var sent = 0;
    var changed = false;
    if (assignee !== ticket.assignee && !(assignee === null && !ticket.assignee)) {
      var acc = assignee ? account(assignee) : null;
      if (assignee && (!acc || !acc.active || !isStaff(assignee))) {
        notify("Tickets can only be assigned to active technicians or administrators.", "save-changes");
        return;
      }
      sent += assignTicket(ticket, actor, assignee, at);
      changed = true;
    }
    if (status !== ticket.status) {
      sent += setStatus(ticket, actor, status, at);
      changed = true;
    }
    notify(changed
      ? "Ticket #" + ticket.id + " updated. " + emailNote(sent)
      : "Nothing changed: the status and the assignee are the same as before.",
      "save-changes");
  }

  function emailNote(sent) {
    if (sent === 0) return "No email was needed.";
    return plural(sent, "simulated email", "simulated emails") + " queued.";
  }

  function submitNote(ticket, raw) {
    var text = raw.trim();
    if (!text) {
      ui.errors = { note: "Write a note before adding it." };
      ui.draft = { note: raw };
      render("note-text");
      announce(ui.errors.note);
      return;
    }
    var result = addNote(ticket, me(), text.slice(0, MAX_TEXT), now());
    ui.errors = null;
    ui.draft = null;
    var message = "Note added. " + emailNote(result.sent);
    if (result.stopsClock) {
      message += " This was the first reply from staff, so the response clock stopped: SLA " +
        slaStatus(ticket, now()).toLowerCase() + ".";
    }
    notify(message, "add-note");
  }

  /* New ticket */

  function viewNew() {
    var errors = ui.errors || {};
    var draft = ui.draft || { title: "", description: "", priority: "Medium" };

    function described(id, error) {
      return error ? id + "-error " + id + "-hint" : id + "-hint";
    }

    var title = h("input", {
      type: "text", id: "sim-title", maxlength: String(MAX_TITLE), autocomplete: "off",
      "aria-describedby": described("sim-title", errors.title),
      "aria-invalid": errors.title ? "true" : null, "data-focus": "title"
    });
    title.value = draft.title;
    var description = h("textarea", {
      id: "sim-description", rows: "5", maxlength: String(MAX_TEXT),
      "aria-describedby": described("sim-description", errors.description),
      "aria-invalid": errors.description ? "true" : null, "data-focus": "description"
    });
    description.value = draft.description;
    var priority = h("select", { id: "sim-priority" });
    PRIORITIES.forEach(function (p) {
      var option = h("option", { value: p, text: p + " (reply within " + SLA_HOURS[p] + (SLA_HOURS[p] === 1 ? " hour)" : " hours)") });
      if (p === draft.priority) option.selected = true;
      priority.appendChild(option);
    });

    return h("form", {
      novalidate: true,
      onsubmit: function (event) {
        event.preventDefault();
        submitTicket(title.value, description.value, priority.value);
      }
    },
      viewHeading("New ticket"),
      h("p", { class: "hint", text: "Use made-up details: this is a simulation, but please do not type real personal information." }),
      h("div", { class: "field" },
        h("label", { for: "sim-title", text: "Title" }),
        h("p", { class: "hint", id: "sim-title-hint", text: "A short summary, up to " + MAX_TITLE + " characters." }),
        errors.title ? h("p", { class: "error", id: "sim-title-error", text: errors.title }) : null,
        title
      ),
      h("div", { class: "field" },
        h("label", { for: "sim-description", text: "Description" }),
        h("p", { class: "hint", id: "sim-description-hint", text: "What happened, and what you have tried." }),
        errors.description ? h("p", { class: "error", id: "sim-description-error", text: errors.description }) : null,
        description
      ),
      h("div", { class: "field" },
        h("label", { for: "sim-priority", text: "Priority" }),
        priority
      ),
      h("button", { type: "submit", class: "btn btn-primary", "data-focus": "raise", text: "Raise ticket" })
    );
  }

  function submitTicket(title, description, priority) {
    var errors = {};
    if (!title.trim()) errors.title = "Enter a title.";
    if (!description.trim()) errors.description = "Enter a description.";
    if (PRIORITIES.indexOf(priority) === -1) priority = "Medium";
    if (errors.title || errors.description) {
      ui.errors = errors;
      ui.draft = { title: title, description: description, priority: priority };
      render(errors.title ? "title" : "description");
      announce("The ticket was not raised. " + [errors.title, errors.description].filter(Boolean).join(" "));
      return;
    }
    var requester = me();
    var before = state.mail.length;
    var ticket = createTicket(requester, title.trim().slice(0, MAX_TITLE),
                              description.trim().slice(0, MAX_TEXT), priority, now());
    var sent = state.mail.length - before;
    var message = "Ticket #" + ticket.id + " raised. " + emailNote(sent) +
      " Response due by " + stamp(ticket.deadline) + ".";
    ui.view = "ticket";
    ui.ticketId = ticket.id;
    ui.errors = null;
    ui.draft = null;
    notify(message, "heading");
  }

  /* Inbox */

  function viewInbox() {
    var name = me();
    var mail = state.mail.filter(function (m) { return m.to === name; })
      .sort(function (a, b) { return b.at - a.at || b.id - a.id; });
    state.seen[name] = state.nextMail - 1;
    var wrap = h("div",
      null,
      viewHeading("Inbox (simulated)"),
      h("p", { class: "hint raised", text: "The email notifications the helpdesk queued for " + name + ", newest first. A real installation emails them from a background worker. Here nothing is sent." })
    );
    if (mail.length === 0) {
      wrap.appendChild(h("p", { class: "empty", text: "No messages yet." }));
      return wrap;
    }
    var list = h("ol", { class: "mail-list" });
    mail.forEach(function (m) {
      var ticket = m.ticketId ? findTicket(m.ticketId) : null;
      list.appendChild(h("li", { class: "mail" },
        h("p", { class: "mail-head" }, h("span", { text: m.subject }), h("span", { class: "when", text: stamp(m.at) })),
        h("div", { class: "mail-body" },
          h("p", { class: "mail-to", text: "To: " + m.to + "@" + EMAIL_DOMAIN }),
          h("p", { class: "mail-lines", text: m.lines.join("\n") }),
          ticket && canSee(ticket, name) ? h("button", {
            type: "button", class: "btn",
            onclick: function () { go("ticket", { ticketId: ticket.id }); },
            text: "Open ticket #" + ticket.id
          }) : null
        )
      ));
    });
    wrap.appendChild(list);
    return wrap;
  }

  /* Users (administrators) */

  function viewUsers() {
    var actor = me();
    var wrap = h("div", null,
      viewHeading("Users"),
      h("p", { class: "hint raised", text: "In the hosted public demo this page is read-only. Here you can try role changes and deactivation, because nothing leaves your browser. The three accounts the showcase signs in as cannot be changed. Accounts are never deleted." })
    );
    var tbody = h("tbody");
    Object.keys(state.accounts).forEach(function (name) {
      var acc = state.accounts[name];
      var cell;
      if (name === actor) {
        cell = h("td", { text: "This is you. Use Password to change your own." });
      } else if (PROTECTED[name]) {
        cell = h("td", { text: "Used by the showcase" });
      } else {
        var select = h("select", { "aria-label": "Role for " + name, "data-focus": "role-" + name });
        ROLES.forEach(function (r) {
          var option = h("option", { value: r, text: r });
          if (r === acc.role) option.selected = true;
          select.appendChild(option);
        });
        cell = h("td", null, h("div", { class: "row-actions" },
          select,
          h("button", {
            type: "button", class: "btn", "data-focus": "save-role-" + name,
            onclick: function () { changeRole(name, select.value); },
            text: "Save role"
          }),
          h("button", {
            type: "button", class: "btn", "data-focus": "active-" + name,
            onclick: function () { toggleActive(name); },
            text: acc.active ? "Deactivate" : "Reactivate"
          })
        ));
      }
      tbody.appendChild(h("tr", null,
        h("th", { scope: "row", class: "note-author", text: name }),
        h("td", { text: acc.role }),
        h("td", { text: acc.active ? "Active" : "Deactivated" }),
        cell
      ));
    });
    wrap.appendChild(h("div", { class: "table-scroll", role: "region", "aria-label": "Accounts", tabindex: "0" },
      h("table", { class: "data-table" },
        h("caption", { class: "visually-hidden", text: "Accounts" }),
        h("thead", null, h("tr", null,
          h("th", { scope: "col", text: "Username" }),
          h("th", { scope: "col", text: "Role" }),
          h("th", { scope: "col", text: "Status" }),
          h("th", { scope: "col", text: "Changes" })
        )),
        tbody
      )
    ));
    return wrap;
  }

  function openAssignedTo(name) {
    return state.tickets.filter(function (t) {
      return t.assignee === name && (t.status === "Open" || t.status === "In Progress");
    }).length;
  }

  function audit(action, target, change) {
    state.audit.push({ at: now(), actor: me(), action: action, target: target, change: change, from: ADMIN_ADDRESS });
  }

  function changeRole(name, role) {
    var acc = account(name);
    if (!acc || PROTECTED[name] || ROLES.indexOf(role) === -1) return;
    var message;
    if (acc.role === role) {
      message = name + " already has the role " + role + ". Nothing changed.";
    } else {
      var old = acc.role;
      acc.role = role;
      audit("Role changed", name, old + " → " + role);
      var recipients = new Recipients();
      recipients.add(name, "account_owner", "role_changed");
      var sent = queue(recipients, { oldRole: old, newRole: role }, now());
      var kept = old !== "user" && role === "user" ? openAssignedTo(name) : 0;
      message = name + " is now " + (role === "admin" ? "an admin" : "a " + role) + ". " +
        "The change is in the audit log. " + emailNote(sent) +
        (kept ? " " + plural(kept, "open ticket is", "open tickets are") + " still assigned to them: history is never rewritten, so reassign from the dashboard." : "");
    }
    notify(message, "save-role-" + name);
  }

  function toggleActive(name) {
    var acc = account(name);
    if (!acc || PROTECTED[name]) return;
    acc.active = !acc.active;
    var message;
    if (acc.active) {
      audit("Account reactivated", name, "");
      var recipients = new Recipients();
      recipients.add(name, "account_owner", "account_reactivated");
      var sent = queue(recipients, {}, now());
      message = name + " was reactivated. " + emailNote(sent);
    } else {
      audit("Account deactivated", name, "");
      var kept = openAssignedTo(name);
      message = name + " was deactivated and signed out everywhere." +
        (kept ? " " + plural(kept, "open ticket keeps", "open tickets keep") + " them as the assignee until someone reassigns " + (kept === 1 ? "it." : "them.") : "");
    }
    notify(message, "active-" + name);
  }

  /* Audit log (administrators) */

  function viewAudit() {
    var kinds = [["all", "All"], ["accounts", "Account changes"], ["signins", "Sign-ins"]];
    var events = state.audit.filter(function (e) {
      if (ui.auditKind === "accounts") return !SIGN_IN_ACTIONS[e.action];
      if (ui.auditKind === "signins") return !!SIGN_IN_ACTIONS[e.action];
      return true;
    }).sort(function (a, b) { return b.at - a.at; });

    var chips = h("ul", { class: "chips", "aria-label": "Show" });
    kinds.forEach(function (k) {
      chips.appendChild(h("li", null, h("button", {
        type: "button", class: "chip", "aria-pressed": ui.auditKind === k[0] ? "true" : "false",
        "data-focus": "audit-" + k[0],
        onclick: function () { ui.auditKind = k[0]; render("audit-" + k[0]); },
        text: k[1]
      })));
    });

    var tbody = h("tbody");
    events.forEach(function (e) {
      tbody.appendChild(h("tr", null,
        h("td", { class: "when", text: stamp(e.at) }),
        h("td", { text: e.actor }),
        h("td", { text: e.action }),
        h("td", { text: e.target }),
        h("td", { text: e.change }),
        h("td", { class: "when", text: e.from })
      ));
    });

    return h("div", null,
      viewHeading("Audit log"),
      h("p", { class: "hint raised", text: "Newest first. Events cannot be edited or deleted. Passwords and session cookies are never recorded." }),
      chips,
      h("div", { class: "table-scroll", role: "region", "aria-label": "Audit events", tabindex: "0" },
        h("table", { class: "data-table" },
          h("caption", { class: "visually-hidden", text: "Audit events" }),
          h("thead", null, h("tr", null,
            h("th", { scope: "col", text: "When" }),
            h("th", { scope: "col", text: "Who" }),
            h("th", { scope: "col", text: "Action" }),
            h("th", { scope: "col", text: "Account" }),
            h("th", { scope: "col", text: "Change" }),
            h("th", { scope: "col", text: "From" })
          )),
          tbody
        )
      )
    );
  }

  var VIEWS = {
    list: viewList,
    ticket: viewTicket,
    "new": viewNew,
    inbox: viewInbox,
    users: function () { return account(me()).role === "admin" ? viewUsers() : viewList(); },
    audit: function () { return account(me()).role === "admin" ? viewAudit() : viewList(); }
  };

  /* ---------- Clock ---------- */

  function moveClock() {
    var before = {};
    state.tickets.forEach(function (t) { before[t.id] = slaStatus(t, now()); });
    state.offset += 30 * MINUTE;
    var at = now();
    var changes = [];
    state.tickets.forEach(function (t) {
      var after = slaStatus(t, at);
      if (canSee(t, me()) && after !== before[t.id]) changes.push("#" + t.id + " is now " + after);
    });
    notify("The simulated clock moved forward 30 minutes. " +
      (changes.length
        ? changes.slice(0, 4).join(", ") + (changes.length > 4 ? ", and " + (changes.length - 4) + " more" : "") + "."
        : "No ticket you can see changed its SLA status."),
      "clock");
  }

  /* ---------- Role tabs ---------- */

  roleBar.setAttribute("role", "tablist");
  roleBar.setAttribute("aria-label", "Sign in as");
  panel.setAttribute("role", "tabpanel");
  var tabs = Array.prototype.slice.call(roleBar.querySelectorAll("[data-role]"));
  tabs.forEach(function (tab) {
    tab.id = "sim-role-" + tab.getAttribute("data-role");
    tab.setAttribute("role", "tab");
    tab.setAttribute("aria-controls", panel.id);
  });

  reset();
  var first = true;
  var selectRole = site.makeTabs(tabs, function (index) {
    var role = ROLE_ORDER[index];
    panel.setAttribute("aria-labelledby", tabs[index].id);
    if (!first && role === ui.role) return;
    var keepFlash = first;
    ui = freshView(role);
    render(null);
    if (!keepFlash) {
      announce("Signed in as " + PERSONAS[role].user + ", " + PERSONAS[role].label.toLowerCase() + ".");
    }
    first = false;
  });
  selectRole(0, false);
})();
