# Recording script: ZERO_BUG_ZONE (DD-2026-B41DDED6)

**নিজের গলায় record করতে হবে। AI voice নিষিদ্ধ (guide PDF, page 14)।**

`/` = ছোট শ্বাস, `//` = এক সেকেন্ড থামো, **মোটা** = জোর দাও, `...` = টেনে বলো, `?` = গলা উপরে।

## 1. Approach (target 1:00)

**problem** | ভঙ্গি: গম্ভীর, ধীরে শুরু। শেষ প্রশ্নে গলা উপরে

> একটা দুর্যোগ এলাকা। / ২৪০ tick সময়। / আর প্রতি map-এ ১৪৫ থেকে ২০৫টা order!
>
> সব order deliver করা... **কোনো** fleet-এর পক্ষেই সম্ভব না। //
>
> তাহলে কোনটা নেব, / আর কোনটা **ছাড়ব**?

Screen: Title: ZERO_BUG_ZONE, DD-2026-B41DDED6. তারপর Viewer: Gale Corridor, order চারদিকে spawn হচ্ছে। Text: 145-205 orders, 240 ticks

**routing** | ভঙ্গি: আত্মবিশ্বাসী, বন্ধুকে বোঝানোর মতো

> আমরা team **Zero Bug Zone**। / আমাদের bot প্রতি tick-এ পুরো fleet-এর plan নতুন করে সাজায়, / কিন্তু চালায় **শুধু প্রথম step**।
>
> কেন? / কারণ fixed route বানালে, একটা নতুন order বা storm এলেই / সেটা অচল!

Screen: Diagram: পুরো plan আঁকা, শুধু প্রথম step জ্বলে ওঠে, পরের tick-এ plan বদলায়

**priority** | ভঙ্গি: হিসাবের ভঙ্গি, সংখ্যায় জোর

> প্রতিটা trip-এর লাভ থেকে / সময় আর battery-র খরচ বাদ দিই।
>
> ফল? / চারটা public map-এ CRITICAL order-এর **৯০%** deliver হয়েছে। / আর STANDARD-এর ৪৬%।

Screen: Bar: CRITICAL 139/154, STANDARD 106/229

**fleet** | ভঙ্গি: তুলনা, দ্বিতীয় সংখ্যায় গলা উঁচু

> Fleet-এ শুধু দ্রুত Scout নিলেই তো হয়, তাই না? / **না।**
>
> ১৪টা test map-এ বেশি Scout নিয়ে average ৬০১, / আর balanced fleet-এ **৬৫৯**।
>
> Scout দ্রুত ঠিকই, / কিন্তু ৪ কেজির বেশি তুলতে পারে না।

Screen: তিন class-এর icon। Text: balanced 659 vs Scout-heavy 601 (14 test maps)

**battery** | ভঙ্গি: শান্ত, নিশ্চিত

> Battery-তে trip-এর হিসাব করা খরচের সাথে / ৮ unit reserve রাখি।
>
> ৫ করেও দেখেছি, পরিষ্কার লাভ পাইনি। / তাই **নিরাপদটাই** রেখেছি। //

Screen: Diagram: trip-এর খরচ + 8 reserve

## 2. Live replay (target 1:30)

**scan** | ভঙ্গি: উত্তেজনা বাড়াও, খেলার ধারাভাষ্যের মতো

> চলুন, আসল replay দেখি! / Gale Corridor, tick ২৫।
>
> D02 Scout charge শেষ না করেই ছুটল recon zone-এর দিকে। / Tick ২৮... scan! / **৬টা hidden order** খুলে গেল।
>
> আর tick ৪১-এ, এই Scout নিজেই তার একটা CRITICAL order / সময়মতো পৌঁছে দিল।

Screen: Viewer, Gale Corridor, tick 22-41, follow D02_S

**storm** | ভঙ্গি: একটু চাপা গলা, শেষে স্বস্তি

> একই map, tick ১০২। / D03 Scout-এর সোজা পথটা / **storm-এর ভেতর দিয়ে**।
>
> Storm-এ battery খরচ ২.৪ গুণ! / তাই bot পাশ দিয়ে ঘুরে hub H3-তে পৌঁছাল।
>
> রাস্তা একটু বাড়ল, / কিন্তু storm-এ ঢুকতে হলো না।

Screen: Viewer, Gale Corridor, tick 102-110, follow D03_S

**nfz** | ভঙ্গি: টানটান, দ্রুত

> এবার Cold Chain Surge, tick ১২৩। / সামনে active **no-fly zone**।
>
> সোজা গেলে ভেতরে ঢুকে যেত, আর safety score কমত।
>
> D02 cargo নিয়ে zone-এর কিনারা ঘেঁষে বেরিয়ে গেল। / Violation? / **শূন্য।**

Screen: Viewer, Cold Chain Surge, tick 123-131, follow D02_S

**blackout** | ভঙ্গি: সমস্যা থেকে সমাধান

> এই map-এই tick ৯০ থেকে ১৩৫, / hub H1-এ **power নেই**।
>
> বেশ কয়েকটা drone তখন H2 আর H3-তে গিয়ে charge নিচ্ছে।
>
> তবু এই সময়েও / ৩০টা delivery হয়েছে!

Screen: Viewer, Cold Chain Surge, tick 88-137, দ্রুত চালানো; H1, H2, H3 দেখা যায়

**relay** | ভঙ্গি: গল্প বলার মতো, ধাপে ধাপে

> শেষে Frontier Relay, / আমাদের **সবচেয়ে কঠিন** map।
>
> D07 Runner দুটো order নিয়ে বের হলো। / একটা drop করল, battery কমে গেল...
>
> Tick ১৫১-তে relay hub H3-এর power ফিরল। / আর D07 **প্রায় তখনই** সেখানে পৌঁছাল!
>
> Charge নিয়ে / দ্বিতীয় order-টাও পৌঁছে দিল।

Screen: Viewer, Frontier Relay, tick 138-166, follow D07_R

**outcome** | ভঙ্গি: গর্ব, কিন্তু চিৎকার না। প্রতিটা শূন্যের আগে থামো

> চার map মিলিয়ে public score **৬৮৭.৬**।
>
> Crash / শূন্য। / NFZ violation / শূন্য। / Invalid action / শূন্য। //

Screen: চার map-এর score: 714.06, 719.03, 738.81, 647.49। Text: 0 crash, 0 NFZ, 0 invalid

## 3. Edge cases (target 1:00)

**unseen** | ভঙ্গি: কৌতূহলী

> কিন্তু private map তো আমরা দেখিনি! / তাই নিজেরাই hidden map-এর মতো / test map বানিয়েছি।
>
> আলাদা রাখা ২৯টা map-এ আমাদের প্রথম rule-based bot পেয়েছিল ৬৩২। / এখনকার bot? / **৬৯৫।**

Screen: Bar: 632.3 vs 694.7, একই 29 map

**cases** | ভঙ্গি: চটপটে, তালিকার মতো

> কম budget-এর map-এ average ৬৯৮। / কম pad আর blackout-এর map-এ ৭১৫।
>
> Public map-এর তিনটা recon zone-ই scan হয়েছে, / তাই সব hidden order আমাদের plan-এ এসেছে।

Screen: চারটা card: tight budget 698, pad/blackout 715, hidden orders 3/3 zone, relay 514

**overfit** | ভঙ্গি: স্বীকারোক্তির মতো, খোলামেলা

> একটা ভুলও ধরেছি। //
>
> Cold Chain-এ ৯টা Scout-এর fleet public score বাড়িয়েছিল। / দেখতে দারুণ!
>
> কিন্তু ওই map-এর ৮টা বদলানো version-এ তার average ৭১২। / আর ৭ Scout, ৪ Runner-এর **৭৪২**।
>
> তাই fleet **বদলে ফেলেছি**।

Screen: Before/after fleet: 9S 1R 1H থেকে 7S 4R 0H। Text: 712 থেকে 742 (8 maps)

**safety** | ভঙ্গি: শান্ত, ভরসার গলা

> আলাদা রাখা মোট ৫৮টা map-এ / একটাও crash হয়নি।
>
> কারণ ওড়ার আগেই bot হিসাব করে, / wind, storm আর no-fly zone পেরিয়ে hub-এ ফেরার battery থাকবে কিনা।
>
> Wind মাত্র ২০ tick আগে জানা যায়, / তাই লম্বা trip-এ বাড়তি battery ধরে রাখি। //

Screen: Text: 58 held-out maps, 0 crash

## 4. Limits (target 0:30)

**weak** | ভঙ্গি: সৎ, নিচু গলা। লজ্জা না, স্বাভাবিক

> এবার সত্যি কথা। / আমাদের দুর্বলতাও আছে।
>
> সাড়ে সাত কেজির বেশি order-এর / মাত্র **২১%** deliver করতে পারি।
>
> লম্বা relay map-এ score সবচেয়ে কম। / আর blackout-এ কিছু drone বিদ্যুৎহীন hub-এই বসে থাকে।
>
> Relay hub-এ আমরা charge নিই, / কিন্তু এক drone থেকে আরেক drone-এ cargo হাতবদল / bot এখনো plan করে না।

Screen: Bar: heavy orders 27/131। Frontier score 647.49

**seed** | ভঙ্গি: হালকা হাসি

> Public score-এ একটু ভাগ্যও আছে! / ২০টা random seed-এর average ৬৮০, / আমরা সেরাটা নিয়েছি।

Screen: Text: seed 12 = 687.6, 20 seeds average = 680

**ai** | ভঙ্গি: আন্তরিক, ক্যামেরার দিকে বলার মতো

> প্রথম bot লিখেছে ChatGPT, / planner, test আর এই video-র graphics করেছে Claude Code।
>
> আর আমরা ঠিক করেছি কোনটা আগে, / hidden map-এর performance, আর **zero crash**।
>
> আমরা Zero Bug Zone। / ধন্যবাদ।

Screen: Text: ChatGPT: first bot. Claude Code: planner, tests, video
