# The program brief is one card kept current, not a thread everyone replies to

The region's schedule email goes to the conducting and supporting Ishangas, the practice correction Ishangas, the program coordinators and the centre coordinator, and asks everyone to *reply all*. Reply-all is doing two jobs, and only the second is hard to replace: circulating the facts, and letting every person see every other person's confirmation without a coordinator relaying it eight times.

Copying that shape into chat would mean a group per program. A bot cannot create a Telegram group, so a human would have to make one, add the bot, add eight people and clean it up afterwards, for every program the region runs — and each reply would then notify all eight. The region would mute it within a week, which loses the very thing the exercise exists for.

So the brief is a **card**, not a thread. Every recipient gets their own copy carrying the same roster; the moment anybody answers, every other copy is rewritten in place. Mutual awareness is preserved and the notification cost drops to zero — nobody is told about somebody else's answer, the picture is simply correct whenever they look. A `brief_recipient` row per person holds their standing and the provider reference for their copy, which is what makes the rewrite possible.

This depends on a capability email does not have and WhatsApp's Cloud API does not offer: editing a sent message. `BaseChannel.can_update_sent_messages` states it honestly rather than assuming it, so Telegram gets live cards, email recipients get the same brief with a Confirm link that feeds the same roster, and WhatsApp will fall back to re-posting when it arrives. Answers from any of the three land on everybody's card the same way (ADR-0002's abstraction holds).

Automatic circulation is off until `brief-lead-days` is set above zero. The alternative — briefs going out on the next cron tick after deploy — writes to real people before anybody has looked at what the card says.
