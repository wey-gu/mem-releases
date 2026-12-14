# Release Notes Worksheet — Nowledge Mem 0.10.138

- Previous published GA **v0.10.137** (2026-12-13)

- Frozen source `835c73f5b1c30cff2a2f6ae4e0e7e618e49367f7`

- OpenAPI changed. SHA-256 `3f6523b7c30f8ba761bcbc3083a8cfcf228f6f8324fa6c0d86b9459216ff294b`

- Scope covers the Mem App. Cloud-only and browser extension store releases are excluded.

## Commit and PR classification

| Commit / PR | Decision | Category | Note or reason |
| --- | --- | --- | --- |
| `835c73f5b1c3` (#13855) | Exclude | — | Release version update only. |
| `202c8d091d48` (#13666) | Highlight | highlights | Mem resumes automatic capture when Codex replaces a session’s history. It keeps the messages you’ve already saved and adds only the missing exchanges it can verify. |
| `032354f75c8f` (#12573) | Highlight | highlights | Restore an archived Memory from its detail view. If you have permission to edit it, choose Restore to bring back the latest version with its original content and Space. |
| `74c608b474c5` (#13852) | Exclude | — | Build performance measurement. |
| `8d4e22073a51` (#13850) | Exclude | — | Test scheduling only. |
| `b3a457dce073` (#13673) | Changelog | fixed | If Mem is busy when you create a Thread, it now retries automatically. If it still can’t save, it tells you the app is busy. |
| `465b5bf6baf4` (#13752) | Exclude | — | Outside the App release scope. |
| `6775b7d65691` (#13829) | Exclude | — | Hosted Team sign-in administration. |
| `61e7ee7e5f45` (#13827) | Exclude | — | Hosted directory synchronization. |
| `594b7c5b9160` (#13825) | Exclude | — | Hosted Team sign-in administration. |
| `27ae16e50b83` (#13821) | Exclude | — | Hosted Team sign-in administration. |
| `2c0d5c1a3fd1` (#13674) | Changelog | fixed | Access Anywhere no longer says remote access is off when it can’t confirm the connection has closed. It shows an error and keeps the cleanup instructions available. |
| `7d036e14988c` (#13823) | Exclude | — | Browser test only. |
| `6f7ac83cb67b` (#13779) | Exclude | — | Test reporting only. |
| `4610a6dff488` (#13782) | Changelog | platform | On the command line, finishing one agent registration no longer blocks the next one. |
| `a1ce48e6296b` (#13786) | Exclude | — | Browser extension capture fix belongs to the separately distributed extension. |
| `346452035b77` (#13804) | Exclude | — | Connector operations restricted to the hosted service. |
| `86b1b1f19d63` (#13815) | Exclude | — | Hosted directory synchronization. |
| `ddbf392fea7b` (#13813) | Exclude | — | Home statistics test only. |
| `ccc3b2978406` (#13810) | Exclude | — | Internal gateway optimization. |
| `3923d1f7d16d` (#13808) | Exclude | — | Hosted Team sign-in administration. |
| `7810eb8be644` (#13809) | Exclude | — | Internal tracking notes. |
| `c213905a8f8e` (#13793) | Exclude | — | Hosted Team sign-in administration. |
| `02496c50930b` (#13800) | Exclude | — | Build performance measurement. |
| `2cffdfb80626` (#13801) | Exclude | — | Documentation for hosted connectors. |
| `751c7f2c21db` (#13798) | Exclude | — | Browser test timing only. |
| `93141d317cbf` (#13685) | Exclude | — | Build checks only. |
| `f76b7e49bc40` (#13742) | Exclude | — | Space menu behavior specific to hosted workspace access. |
| `1f5cb94293d8` (#13796) | Exclude | — | Build performance measurement. |
| `6bc192986298` (#13795) | Exclude | — | Search test timing only. |
| `96dd3708cbd4` (#13794) | Exclude | — | Build performance measurement. |
| `7cc0376eabd5` (#13789) | Exclude | — | Test scheduling only. |
| `23fefa43b941` (#13770) | Exclude | — | Hosted service release configuration. |
| `fa5a2c7e4a89` (#13788) | Exclude | — | Hosted Team domain verification. |
| `e0641bed101c` (#13765) | Changelog | improved | Startup, sign-in, and download progress stay visible while animations load, even if the animations never finish loading. |
| `009b882e67bf` (#13784) | Exclude | — | Hosted service test only. |
| `b322f8b11d5e` (#13778) | Exclude | — | Hosted Team sign-in administration. |
| `6f1b1989e6e6` (#13771) | Exclude | — | Browser test timing only. |
| `3af0fdbd3856` (#13776) | Exclude | — | Team sign-in tests only. |
| `dfc40a10a335` (#13766) | Exclude | — | Limited to a staging pilot. |
| `45e58cf427f0` (#13253) | Changelog | improved | Holding ⌘ now shows keyboard shortcuts in all nine supported languages. Settings tabs also have more space between them, and the Docs button appears consistently across pages. |
| `c7421607ae6a` (#13757) | Exclude | — | Internal tracking notes. |
| `c4f840aba5d4` (#13613) | Exclude | — | Connection setup for a hosted workspace migration. |
| `91e79b76ba6f` (#13729) | Changelog | fixed | Sign-in and browser extension pairing now stop if a link contains conflicting information. |
| `46c52675d63c` (#13761) | Exclude | — | Hosted Team authentication. |
| `ac1663f8743f` (#13755) | Exclude | — | Build performance measurement. |
| `712a5c68d653` (#13751) | Exclude | — | Browser test scheduling only. |
| `f21f8238e032` (#13747) | Exclude | — | Hosted Team sign-in recovery. |
| `e6c24cef3b00` (#13753) | Exclude | — | Connectors available only through the hosted service. |
| `db33961e1910` (#13758) | Exclude | — | Hosted search optimization. |
| `20a512b32b3b` (#13748) | Exclude | — | Build checks only. |
| `fc3160af210f` (#13743) | Exclude | — | Browser test timing only. |
| `4e732fb9ad52` (#13749) | Exclude | — | Test scheduling only. |
| `d1b7e96bfa7c` (#13606) | Exclude | — | Hosted workspace migration. |
| `715114e21fbd` (#13735) | Exclude | — | Internal interface refactoring and checks. |
| `edda426dcd60` (#13737) | Exclude | — | Hosted Team sign-in administration. |
| `20e9079aab81` (#13670) | Exclude | — | Internal storage optimization with no documented user-facing effect. |
| `4ed9aae29ba0` (#13185) | Exclude | — | Browser extension capture fix already belongs to the separately distributed extension. |
| `5fa4b407edb4` (#13739) | Exclude | — | Build performance measurement. |
| `0d620bfe089e` (#13728) | Exclude | — | Test scheduling only. |
| `4d22ab81da2c` (#13730) | Exclude | — | Internal code checks. |
| `7f402113887b` (#13587) | Exclude | — | Storage preparation remains unavailable in installed releases. |
| `0830e3cd3b65` (#13734) | Exclude | — | Team sign-in tests only. |
| `06f49edfff73` (#13725) | Exclude | — | Limited to a staging pilot. |
| `5af671dc57e4` (#13688) | Exclude | — | Dependency update only. |
| `5d68a53c42b9` (#13707) | Exclude | — | Internal code checks. |
| `d86fe3bdef0f` (#13724) | Exclude | — | Build performance measurement. |
| `d211a78ff4fb` (#13721) | Exclude | — | Test scheduling only. |
| `f40d094491f0` (#13718) | Exclude | — | Staging sign-in preparation with no available control. |
| `f9cda04ca0c5` (#13714) | Highlight | highlights | If automatic learning stops partway through a Library file, Mem can pick up where it left off. You don’t need to import the file again, and your existing summary stays intact. |
| `cc6529e6b584` (#13712) | Changelog | fixed | Search repair now clears duplicate warnings without waiting for you to save something new. Older oversized conversations once again show instructions for rebuilding search. |
| `f4b059009ca9` (#13716) | Exclude | — | Internal tracking notes. |
| `2b82b1a4e273` (#13720) | Exclude | — | Build performance measurement. |
| `a105b0392367` (#13719) | Exclude | — | Test scheduling only. |
| `6e1d3e83c211` (#13713) | Exclude | — | Build performance measurement. |
| `b0846448d502` (#13705) | Exclude | — | Supporting change already covered by the item about opening source messages after partial distillation. |
| `be266aa7f539` (#13711) | Exclude | — | Staging sign-in preparation. |
| `4b9442f7df2f` (#13655) | Exclude | — | Internal code checks. |
| `63bac3b62e85` (#13709) | Exclude | — | Test scheduling only. |
| `72cf7d4d1e7d` (#13703) | Exclude | — | Internal code checks. |
| `721832a0addd` (#13689) | Exclude | — | Dependency update only. |
| `e71c820c6f61` (#13687) | Exclude | — | Compatibility test dependency update. |
| `69fa79cfbac1` (#13691) | Exclude | — | Hosted Team authentication preparation. |
| `b0ba666b8924` (#13694) | Exclude | — | Internal code checks. |
| `ab8c22f42449` (#13704) | Exclude | — | Build performance measurement. |
| `360d490786aa` (#13698) | Exclude | — | Staging sign-in only. |
| `094b72ddb191` (#13701) | Exclude | — | Test scheduling only. |
| `37f01cb8b8f4` (#13699) | Exclude | — | Build performance measurement. |
| `1ae845879e51` (#13695) | Exclude | — | Test scheduling only. |
| `7d934220ab92` (#13656) | Exclude | — | Internal interface code cleanup. |
| `173d0d1a7aeb` (#13686) | Exclude | — | Test scheduling only. |
| `591a71762962` (#13684) | Exclude | — | Pilot-only Team authentication. |
| `8e36603d0052` (#13682) | Exclude | — | Team sign-in tests only. |
| `704ed5429a07` (#13657) | Changelog | fixed | Bridge can reconnect to your default mailbox after you sign in again. |
| `e186a3792c45` (#13678) | Exclude | — | Team sign-in tests only. |
| `a53ea0b921b0` (#13676) | Exclude | — | Hosted Team authentication. |
| `286533702a1c` (#13669) | Exclude | — | Internal logging configuration. |
| `45a112d47062` (#13609) | Exclude | — | Hosted directory synchronization. |
| `33d14b885441` (#13672) | Exclude | — | Team sign-in tests only. |
| `682e563cba08` (#13653) | Exclude | — | Hosted Team workspace selection. |
| `1b229bee78fc` (#13660) | Exclude | — | Graph tests only. |
| `42a0893cbfbc` (#13668) | Exclude | — | Internal tracking notes. |
| `f6004f95982c` (#13663) | Exclude | — | Daily tests only. |
| `6b4c0c8ea187` (#13665) | Changelog | fixed | Recovering a conversation now preserves existing message links and attachments. |
| `ff9f03bfd13c` (#13616) | Changelog | improved | Merging entities in the Knowledge Graph now keeps the full evidence behind their connections, including the original context. |
| `fcabcd1be906` (#13644) | Changelog | fixed | Mem can recover missing Codex messages when the conversation you saved matches the beginning of the current session history. |
| `11e029a24d01` (#13658) | Changelog | improved | When only part of a conversation has been distilled, you can open the exact messages behind each Memory that was saved. |
| `e0687bfbbd22` (#13597) | Changelog | improved | Changes to a Memory’s labels, importance, confidence, or source save faster when the text stays the same. |
| `bf5407908827` (#13648) | Exclude | — | Hosted service tests only. |
| `0fdf0b91e47f` (#13588) | Changelog | platform | Browser connections you’ve asked Mem to remember now survive a restart. If your saved sign-in is temporarily unavailable, you can retry without starting over. |
| `6ba1e1b8d944` (#13558) | Exclude | — | Internal code checks. |
| `8e8e3165c0e2` (#13645) | Exclude | — | Build resource settings. |
| `95626b6eaab0` (#13633) | Exclude | — | Internal tracking notes. |
| `3652b3b9c70e` (#13640) | Exclude | — | Hosted service tests only. |
| `09e91300e0db` (#13642) | Exclude | — | Home browser test only. |
| `59242072f279` (#13638) | Exclude | — | Hosted Team sign-in administration. |
| `43bd17e33794` (#13635) | Exclude | — | Internal graph repair with no distinct user-facing outcome documented. |
| `e6259fda4f1f` (#13568) | Exclude | — | Test infrastructure optimization. |
| `f1e439659334` (#13626) | Highlight | highlights | Conversations can keep growing past 5,000 messages. Dots and other connected tools now continue saving new messages to the same Thread. |
| `36ff6cfb142b` (#13639) | Changelog | added | Preview a replaced Codex session from the command line to see which messages you can recover before making any changes. |
| `8e19f4d4fa57` (#13636) | Changelog | fixed | Distillation now suggests reducing the conversation length only when the request actually exceeds the model’s limit. |
| `2cfe241e570e` (#13634) | Exclude | — | Build infrastructure optimization. |
| `1aad80e71a74` (#13632) | Exclude | — | Developer documentation only. |
| `6ee444e19bca` (#13621) | Highlight | highlights | When a conversation is too long for the selected model, Processing now explains why and offers Check model so you can review your model settings. |
| `27cdb0d64656` (#13630) | Exclude | — | Hosted Team sign-in setup. |
| `44a3046af81b` (#13631) | Exclude | — | Hosted Team sign-in setup. |
| `06a0edebabf4` (#13619) | Changelog | platform | Desktop uses less processing power while you leave a window open, especially on Windows. |
| `b00b76b1da15` (#13601) | Exclude | — | Automated checks only. |
| `b6fc41f48ea0` (#13618) | Changelog | improved | When extracting connections for the Knowledge Graph, Mem now groups aliases you’ve defined under the connection’s official name. |
| `8d19ed3d3f82` (#13625) | Exclude | — | Hosted search optimization. |
| `bc82100ed331` (#13624) | Exclude | — | Hosted search optimization. |
| `78af2fe27f41` (#13623) | Exclude | — | Hosted search diagnostics. |
| `73067cd4b1f1` (#13598) | Changelog | fixed | You can change an entity or connection type again after undoing an earlier change in the Knowledge Graph. |
| `f1a5cdf50570` (#13595) | Exclude | — | Hosted workspace migration. |
| `d4c6cddb812c` (#13611) | Exclude | — | Internal search coordination with no documented change users can observe. |
| `e38875deee4b` (#13615) | Exclude | — | Team authentication tests and developer documentation. |
| `180d6424ed4e` (#13612) | Exclude | — | Build performance measurement. |
| `36781c3ab0d3` (#13600) | Highlight | breaking | Data Migration is now called Data. Go to Settings → Data to choose where your data lives, back it up, or move it. |
| `1b113eab99ea` (#13605) | Exclude | — | Available only in isolated developer builds. |

## Changes to settings navigation

- Data Migration is now called Data. Go to Settings → Data to choose where your data lives, back it up, or move it.
