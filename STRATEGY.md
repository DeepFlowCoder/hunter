# Hunter Strategy

Hunter is the product's name, and the name of the repository that builds it.

## Vision

<!-- vision: author-approved 2027-01-01 -->

Hunter exists so that a person looking for work has a private copilot that finds the right jobs, prepares them for every step, and shows how the search is going.
It serves one job seeker at a time, with their own data on a computer they trust, and anyone they share it with gets the same deal.
It takes job postings, LinkedIn alert emails, jobs the person finds themselves, their master CV and their interview material, and turns them into fewer, better applications, and into interviews and offers they walk into prepared.
It owns exactly one thing: the person's private job search, from the first posting it finds to the offer they accept.

### Effort goes only where the fit is real

Every job, wherever it comes from, gets a score against the person's own profiles before anything else happens, and the best-matching profile wins.
Below the score needed to apply (75 by default), the tool does not offer to apply, with one exception: a confirmed referral, with a one-line reason that is saved and shown in the weekly summary.
The person can still apply anyway, on purpose, with a one-line reason that is saved, marked as going against the recommendation and shown in the weekly summary.
An introduction from someone inside the company beats a cold application, and it counts only once it is confirmed, not just because the person knows someone there.
The tool keeps a map of who the person knows at each company and suggests whom to ask for an introduction.
A new job source is welcome when it is official and polite and goes through the same score; the score, not a short list of sources, keeps the search from turning into a numbers game.
The number that matters is how many applications get a first call from the company, for each type of role; a feature earns its place by improving that number or by saving the person time.

### The tool does the work, the person makes the calls

Finding jobs, scoring them, tracking deadlines, closing dead ones and writing drafts happen on their own, without being asked.
For jobs that pass the score, the tool can write the tailored CV and cover note before the person decides, so the decision shows the finished case.
The person decides with one tap, as many as they want to take that day, and the home screen shows how the search is going, not a to-do list to empty.
Everything that is waiting has a date; anything late shows as stuck with the next step ready, and anything dead closes itself.
The tool may check other sources on its own, such as company replies in Gmail or interview invites in the calendar, as long as each access is read-only and limited to the job search.
Before every interview, the tool prepares the person from their own stories and offers a spoken practice interview for that company and role.
Practice interviews and real ones are scored with the same checklist, and recordings of real interviews show which weak spots to practice next.
When an offer arrives, a negotiation coach works from the actual terms and helps the person decide what to ask for.
The home screen and the copilot's own tab show cards drawn from the rules the tool already has, and every button leads to the screen and gate that already exist; it copies, opens or proposes, and never sends.

### Nothing goes out unless the person sends it or permits that one send

The tool never sends a message, follow-up, thank-you note or reply for the person.
It writes the draft, copies it, opens the company's official page, fills in the company's own form in a browser it drives and leaves it ready, on a system that keeps its progress between steps it presses only a step's own continue button and never the last one, and the person can take control with one click at any moment.
An application leaves in one of two ways: the person presses Submit on the company's page, or the person gives a permission for that one role and Hunter presses it.
After every send, by the person or by Hunter, the tool keeps the exact receipt, and when the person pressed Submit it asks whether they sent it.
A permission is given only after the person has seen the role's finished case, on a screen that shows that case, never from a notification alone.
A permission covers one send for one role, is never given to several roles with one gesture, lapses after 24 hours, and is removed with one click until the instant of sending.
Hunter sends under a permission only when code checks that every condition holds: the role is still in preparation; it passes the score or carries the person's own recorded reason; the application system has earned sending; every required field has an answer from the person's data, their saved answers or their own text; no captcha, sign-in or "did you use AI" question is pending; the person has not touched the page; a daily cap, which the person sets and which starts at 3, is not reached; and no earlier attempt exists.
If one condition fails, Hunter sends nothing, leaves the application ready for the person's click and says why in one line.
A system earns sending only after 20 of the person's real applications, at least 10 on that system, in which they corrected no field; the code computes it from the receipts and it is not a setting.
No standing rule, quota, batch or schedule sends an application: each send traces to one permission for one role.
Hunter never evades a site's checks or hides that it is automated: it does not solve captchas, rotate emails or fake a human, and it adds no line saying it sent the application.
Hunter types a company site's password only on that site's own sign-in page, from the Mac's secure storage or the person's password manager, after the person saved it once for that site; it never shows it to a model, a file or a log, never creates an account or accepts a site's terms without the person's click, and never retries a failed sign-in.
Where the application system's own page forbids automated submission, Hunter fills the form, leaves it ready and does not send; the click is the person's.
Hunter fills the answers it used to leave to the person, such as consents, work authorization, eligibility and demographic questions, only from text the person saved once by type, shown in its own color for review; salary is saved per role, and a "did you use AI" question is always answered by the person.
Everything a tailored CV or note claims must come from the master CV.
The model may suggest something the master CV implies but does not say; it is marked as a guess, and it goes into a CV only after the person confirms it and adds it to the master CV.
The tool never opens linkedin.com and never automates anything inside LinkedIn; LinkedIn comes in only through the emails LinkedIn sends the person, which are job alerts and recruiter messages, and the person's official contacts export.
Every other source is read from public job boards, official APIs or the company's own site, never by logging in and never through scraping services.
Signing in belongs only to filling the person's own application on that company's page, never to finding or reading jobs.

### Private by default

Personal data stays on the computer where the person's copy runs, encrypted, and never goes into git.
Passwords and keys stay in the computer's secure storage (the Keychain on a Mac) and are never written into a file, a command or a log.
A company site's password is kept for that exact site, is read only by the window's own code after the person unlocks it on the computer, and never reaches the server, a model, a log or a receipt.
Gmail is read-only and limited to job alerts, notes the person emails to themselves, and mail about the person's own hiring processes, including a recruiter's first message.
A model the person chooses per use may read a hiring-process mail to name its company, role, stage and date; the code keeps only what a quote found in that mail proves, and the mail is never saved.
Emails are never saved, except offer emails, which are kept on the computer, encrypted, for the negotiation coach.
Hunter keeps a memory of the person's profile on their computer, in their own words and the notes they confirmed.
The person can read, correct and erase that memory, and it travels with their data export.
Hunter's own side of a conversation is never kept.
Anything Hunter holds may go to an online AI model, always through the person's own key, or through their own Claude subscription as the provider sentence allows.
The person chooses the model for each use, and turns that use on once, on a screen that names the company, the model and what it reads.
The person can read the exact text of every send, and can switch any use off in Ajustes.
Reading a company's application form is a model use like the others: the person turns it on once on a screen that names the company, the model and what it reads.
The model receives only the form's questions and the labels of the saved answers, never the person's name, email, phone or CV.
It chooses among saved answers with fixed tools; it cannot type text of its own, navigate or send.
The model proposes lists in the person's own words, and each item must quote their answers or it is dropped.
When the model reads a posting, it writes each criterion's points, from zero up to that criterion's maximum, and quotes the posting for them; the code checks every quote, a criterion whose quote is not in the posting counts as zero, and only the code adds the points, applies the person's own rules and thresholds, and decides the verdict.
Outside reading a posting, the model never produces a number, such as a score, a percentage or a weight.
Nothing the model proposes is saved until the person chooses it, and writing the lists keeps the previous copy.
An online AI model may be Anthropic or another provider the person chooses per use, with their own key, or, for Anthropic, with their own Claude subscription run through the unmodified Claude Code program on their computer, with all its own tools off; Hunter never asks for, reads or stores a sign-in and never limits how that program signs in, and the choice screen always says which company receives which data and under whose terms.
The copilot is the agent inside each opportunity card: the person types a request in their own words, and the agent answers from the role's posting with its company and title, the master CV with contact details masked, and the person's bank stories.
It runs at most eight tool calls per request, answers in free text, and proposes but never sends; the code drops any number that was not in what it was sent.
The conversation lives in memory only, for six turns and at most 60 idle minutes, never on disk.
The copilot never reads emails, the names of people or recordings of real interviews.
The person turns the copilot on once, on a screen that names what it reads and who receives it, can switch it off in Ajustes, and can read the exact text of every send.
Recordings of real interviews never leave the computer.
Only transcripts of real interviews may go to an online AI model, under the same per-use rule.
The phone reaches the app only through the person's private network (Tailscale), paired once with a QR code, never through the open internet.
Anonymous counts with no company or person names may be shared with other people, opt-in, and never before one person's own search.
The public profile is the one other thing that may be shared with other people.
Hunter drafts it from the memory and the master CV, every sentence traced to them, and it never carries salary or contact details.
It leaves only as the exact text the person approved at that moment, and Hunter never publishes it: the person copies it or downloads it.

### No terminal, safe to share

Everything day to day works in the browser and on the phone, visual first, with no terminal after setup.
A loved one gets either their own copy, as an app they install, or their own account on the person's computer, reached through the private network, with separate data, key and Gmail.
No account can see another account's data, and nothing runs on a public server.
Windows and Linux are welcome for loved ones, as long as they keep the same protections.
Imports and updates never overwrite originals or the person's own edits, and a document that was sent is kept exactly as sent.

### Scope

It is not a bot that applies for you on its own: it applies only to a role the person permitted one by one, never by a standing rule, quota or volume.
It is not a website on someone else's server, not a LinkedIn tool, and not a recruiter's contact manager.
It does not push for more applications, streaks or quotas.
Its tests never use the internet, real passwords or real personal data.

A change fits when it puts effort where the fit and the introductions are, leaves the person as the only one who decides what is sent, keeps personal data on the computer it runs on, and makes the search clearer with fewer decisions.
A change should be pushed back on when it sends any message for the person, sends an application without a single-use permission for that role or by a standing rule, quota or batch, lets a model type text of its own into a company's form, hides or disguises that it is automated, lets a low-scoring job through without a confirmed referral or the person's own recorded choice, opens linkedin.com, saves emails other than offers, reads Gmail beyond what the private-by-default rule names, sends real interview recordings off the computer, puts an unconfirmed claim in a CV, lets one account see another's data, lets the copilot read emails, names of people or real interview recordings, keeps a copilot conversation on disk, publishes anything the person did not approve at that moment, or turns the home screen back into a to-do list.
