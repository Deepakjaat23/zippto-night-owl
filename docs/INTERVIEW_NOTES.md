# Interview notes

## Cleaning
- *Why convert time before deduplicating?* The same order can appear as 19:30Z and 01:00 IST. Compared as text, the copies look different.
- *How do you know removal is safe?* After converting time and city, all 3,702 extra rows match their kept row on every business field. 1,133 were already identical raw rows.
- *Why is Q10 3,702 and not 3,685?* I deduplicate before removing test orders; 17 of the extras are test rows.
- *The refund trap:* refunds are stamped 6 hours after the order. Using refund time would move night refunds into the day.

## Margin
Night order example at 01:00, GMV 475, no discount, Rs 25 fee: 0.22 x 475 + 25 = 129.5 revenue; minus 58 rider, 7 packaging, about 70 store = about -5.5. With free delivery it is about -30.5.
- Store total: 16 stores x 56 nights x 2,300 = Rs 20,60,800. No store-night had zero orders, but the code would still charge one.
- Aggregate as sum of money / sum of orders, not an average of city averages.

## Experiment
- *Intention to treat:* compare everyone as assigned, buyers or not, so randomisation still holds.
- *Why not only night buyers?* Free delivery can change who buys, so that comparison is selection-biased.
- *Conversion vs frequency:* conversion 21.2% vs 21.5% (not significant); orders per night buyer 3.07 vs 3.47 (descriptive).
- *Multiple tests:* Holm correction. Total contribution before store cost (p = 0.02) does not survive it.
- *Novelty:* lift 37% in launch week 1, about 0% in week 8.
- *Store cost and interference:* treatment orders dilute store cost for control orders too, so the variable (before store cost) measure is the cleaner comparison.
- *Weak spot:* tenure differs by 3 days between arms (p = 0.009); adjusting for it barely changes results.

## Recommendation
- Free delivery costs about Rs 25 of margin per night order.
- With the fee restored night still loses about Rs 3.7 lakh per 8 weeks, so the fee alone is not enough.
- Gurugram and Hyderabad see about 23 orders per store-night; break-even at a Rs 25 fee is roughly 37.
- *Biggest assumption:* 75% of demand moves to the remaining stores after consolidation. There is no location data to verify it, hence the pilot.
- *What would change my mind:* evidence that night service raises day orders (needs a holdout), or retained demand or rider cost very different from assumed.
