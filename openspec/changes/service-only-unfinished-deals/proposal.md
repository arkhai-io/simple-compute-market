## Why

A compute storefront's deal servicing never finishes with a deal. Each cycle pages every
deal the storefront has registered (`SellerSession.page`, `kit/deal-servicing`), and for
each committed one reads its payment and dispute authorities, however long ago it ended.
Nothing takes a deal off the page.

- **The work grows with every deal ever made.** A storefront's cycle, and its requests to
  the payment and dispute authorities, grow with its history rather than with the deals it
  is delivering. A cycle holds one page of 100 deals, so past that a live deal is reached
  less often the more finished deals sit beside it.
- **The VM end-to-end lane shows it.** In one CI run its storefront read 1 deal in its
  first cycle that read any and 36 in its last, and 3,323 of its requests were reads of the
  dispute authority's record for 37 deals. The cycles its stages step, and the pauses that
  wait for a cycle to end, took about 200 of the scenarios' 906 seconds. The mean pause
  grew from 0.6 to 2.7 seconds over the run.

## What Changes

- A deal is **finished** once nothing the storefront does by itself can change it. The
  servicing cycle leaves finished deals off its page, so it reads no authority for them.
- A finished deal returns to servicing when something reaches it: a case found by
  respondent discovery, a site's report or its correction, or an operator's or a buyer's
  request. Discovery reads each dispute authority once per cycle, whatever the number of
  deals, so a late case is still found with no read of the deal itself.
- State: **proposed; design not started.**

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `deal-lifecycle`: when a deal is finished, what a servicing cycle covers, and what
  returns a finished deal to servicing.

## Non-Goals

- Do not refuse or ignore a late case. The requirement "A late case moves no paid-out
  money" stands, a late ruling's delivery end included.
- Do not change when evidence may be pruned, nor delete a finished deal's records.
- Do not change the order of the steps a serviced deal takes.

## Open questions

- **What finished requires.** The candidates are the delivery end recorded, physical
  recovery complete, every part's last payout observed, every case closed, and no filing,
  repair or site correction outstanding. "Evidence outlives the deal and its cases" waits
  for the same events and then the Agreement's dispute window.
- **Whether the dispute window is part of it.** Waiting out the window keeps a deal on the
  page for days after its last payout; not waiting relies on discovery for every case filed
  inside it. Pruning observes payouts and case closes through `watch`, so whichever is
  chosen must leave pruning what it reads.
- **An uncommitted deal.** One is paged today so that an uncommitted surrender still gets
  its physical end. What finishes it, when it never commits, needs its own rule.
- **A deal discovery cannot cover.** Discovery skips a deal with no dispute authority, or
  whose authority's credential is unusable; whether such a deal can be finished.
- **What the payment authority may still record** after a part's last payout, such as a
  reversal made there directly, and whether anything but a read of the deal reports it.
- **Whether finished is stored or derived.** A stored mark needs a migration for the deals
  a storefront already holds; a derived one needs a query that stays cheap as they grow.
- **What the lanes show.** A lane's scenarios leave deals in many states. The design states
  which of them become finished, and so how much of the lane's time this returns.

## Impact

- `kit/deal-servicing`: the page's query, the servicing cycle, and whatever returns a deal
  to servicing.
- The VM and bare-metal storefronts, which both run the kit's cycle; a migration in each if
  the mark is stored.
- `openspec/specs/deal-lifecycle/`: its specification, and its companion's "The kit owns
  each deal's servicing order", which says every registered deal is paged.
