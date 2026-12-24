<!--- Copyright 2021 eprbell --->

<!--- Licensed under the Apache License, Version 2.0 (the "License"); --->
<!--- you may not use this file except in compliance with the License. --->
<!--- You may obtain a copy of the License at --->

<!---     http://www.apache.org/licenses/LICENSE-2.0 --->

<!--- Unless required by applicable law or agreed to in writing, software --->
<!--- distributed under the License is distributed on an "AS IS" BASIS, --->
<!--- WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. --->
<!--- See the License for the specific language governing permissions and --->
<!--- limitations under the License. --->

# Supported Countries and Accounting Methods

## Table of Contents
* **[Introduction](#introduction)**
* **[Accounting Methods](#accounting-methods)**
* **[Countries](#countries)**
  * [Generic](#generic)
  * [Ireland](#ireland)
  * [Japan](#japan)
  * [Spain](#spain)
  * [USA](#usa)
    * [Income and Conversions](#income-and-conversions)
    * [Per-Wallet Application from 2025](#per-wallet-application-from-2025)
    * [US Sources](#us-sources)

## Introduction
RP2 supports most countries each of which has different accounting methods and report generators, as explained in the sections below. Some countries have direct support (by means of a country-specific RP2 plugin), but other countries can still benefit from RP2 via the generic country plugin (see below).

## Accounting Methods
RP2 supports the following accounting methods (although not all countries support all accounting methods):
  * [FIFO](https://en.wikipedia.org/wiki/FIFO_and_LIFO_accounting): lots acquired first are disposed of first;
  * [LIFO](https://en.wikipedia.org/wiki/FIFO_and_LIFO_accounting): lots acquired last are disposed of first (opposite of FIFO);
  * [HIFO](https://en.wikipedia.org/wiki/FIFO_and_LIFO_accounting): lots with the highest `spot_price` (the price per unit in the input) are disposed of first. Purchase fees don't affect this order, and neither does an explicit `fiat_in_no_fee` or `fiat_in_with_fee`, so it can differ from the order by cost per unit: e.g. 1 coin bought at $100 with a $50 fee ($150 per coin) is disposed of after 1 coin bought at $120 without fees;
  * LOFO: lots with the lowest `spot_price` are disposed of first (opposite of HIFO);
  * HIFO_BASIS (`hifo_basis`): lots with the highest cost basis per unit are disposed of first: `fiat_in_with_fee` / `crypto_in`, the cost basis that gains and losses use, with purchase fees and an explicit `fiat_in_with_fee`. E.g. 1 coin bought at $100 with a $50 fee ($150 per coin) is disposed of before 1 coin bought at $120 without fees;
  * LOFO_BASIS (`lofo_basis`): lots with the lowest cost basis per unit are disposed of first (opposite of HIFO_BASIS).

A method means the same in every year, with universal and per-wallet application: e.g. HIFO always sorts lots by `spot_price`. The `-m` option, the `accounting_methods` section and `unused_basis_allocation_method` take the lowercase name (e.g. `hifo_basis`).

When lots tie (e.g. lots bought at the same instant with FIFO, or at the same price with HIFO), RP2 takes first the lot acquired first and, among lots acquired at the same instant, the lot in the lower row of the input (LIFO: the lot acquired last, then the higher row). With [per-wallet application](user_faq.md#how-do-i-use-per-wallet-application), the coins that a transfer or the allocation at the switch moves to a wallet keep the acquisition date and the row of the lot they come from, so ties are broken as in universal application; pieces of the same lot in a wallet are taken in the order they arrived there, with every method, which doesn't change any amount. Since the row is the last key, the order of the rows decides between lots acquired at the same instant that tie on the method's key (e.g. on price with HIFO, even if their fees differ): moving such rows in the input can change the result.

## Countries

### Generic
This is a placeholder country that is meant to be used by people of countries that are yet unsupported by RP2. It produces a country-agnostic, detailed report and supports the FIFO, LIFO, HIFO and LOFO accounting methods (which can be selected with the `-m` option). It requires the definition of two environment variables:
* `CURRENCY_CODE`: [ISO 4217](https://en.wikipedia.org/wiki/ISO_4217) string representing the currency used;
* `LONG_TERM_CAPITAL_GAINS`: period in days after which sold assets trigger long-term capital gains instead of short-term ones. Days are 24-hour periods, and a sale exactly this many days after the purchase is already long-term: e.g. with 365, a coin bought on March 1st, 2021 at noon is long-term if sold on March 1st, 2022 at noon, and short-term if sold a minute earlier. For countries that don't have short/long-term capital gains a very large number can be used (e.g. 1000000000).
To set environment variables for the generic RP2 executable on Unix-like systems:
```
CURRENCY_CODE=eur LONG_TERM_CAPITAL_GAINS=1000000000 rp2_generic...
```
To set environment variables for the generic RP2 executable on Windows systems:
```
Set CURRENCY_CODE=eur LONG_TERM_CAPITAL_GAINS=1000000000 rp2_generic...
```
RP2 Generic supports the following features:
* Generic RP2 executable: `rp2_generic`.
* Accounting methods (note that these methods use [universal application](https://www.forbes.com/sites/shehanchandrasekera/2020/09/17/what-crypto-taxpayers-need-to-know-about-fifo-lifo-hifo-specific-id/), not per-wallet application):
  * [FIFO](https://en.wikipedia.org/wiki/FIFO_and_LIFO_accounting),
  * [LIFO](https://en.wikipedia.org/wiki/FIFO_and_LIFO_accounting),
  * [HIFO](https://en.wikipedia.org/wiki/FIFO_and_LIFO_accounting),
  * LOFO.
* [Output generators](https://github.com/eprbell/rp2/blob/main/docs/output_files.md):
  * [rp2_full_report](https://github.com/eprbell/rp2/blob/main/docs/output_files.md#rp2-full-report-transparent-computation): comprehensive report (valid for any country), with complete transaction history, lot relationships/fractions and computation details;
  * [open_positions](https://github.com/eprbell/rp2/blob/main/docs/output_files.md#open-positions-report-unrealized-gains): report on assets with non-zero crypto balance (valid for any country): unrealized gains / losses, portfolio weighting, and more.

### Ireland
RP2 support for Ireland includes the following features:
* Ireland-specific RP2 executable: `rp2_ie`.
* Accounting methods (note that in Ireland [specific](https://www.revenue.ie/en/tax-professionals/tdm/income-tax-capital-gains-tax-corporation-tax/part-19/19-04-03.pdf) [rules](https://www.revenue.ie/en/gains-gifts-and-inheritance/transfering-an-asset/selling-or-disposing-of-shares.aspx) apply to assets bought and sold within a 4 week window: this is **NOT** yet supported by RP2):
  * [FIFO](https://en.wikipedia.org/wiki/FIFO_and_LIFO_accounting).
* [Output generators](https://github.com/eprbell/rp2/blob/main/docs/output_files.md):
  * [rp2_full_report](https://github.com/eprbell/rp2/blob/main/docs/output_files.md#rp2-full-report-transparent-computation): comprehensive report (valid for any country), with complete transaction history, lot relationships/fractions and computation details;
  * [tax_report_ie](https://github.com/eprbell/rp2/blob/main/docs/output_files.md#tax-report-ie-advisor-friendly-report): tax report meant to be read by tax preparers;
  * [open_positions](https://github.com/eprbell/rp2/blob/main/docs/output_files.md#open-positions-report-unrealized-gains): report on assets with non-zero crypto balance (valid for any country): unrealized gains / losses, portfolio weighting, and more.

### Japan
RP2 support for Japan includes the following features:
* Japan-specific RP2 executable: `rp2_jp`.
* Accounting methods:
  * [Total Average Method](https://en.wikipedia.org/wiki/Average_cost_method).
* [Output generators](https://github.com/eprbell/rp2/blob/main/docs/output_files.md):
  * [rp2_full_report](https://github.com/eprbell/rp2/blob/main/docs/output_files.md#rp2-full-report-transparent-computation): comprehensive report (valid for any country), with complete transaction history, lot relationships/fractions and computation details;
  * [tax_report_jp](https://github.com/eprbell/rp2/blob/main/docs/output_files.md#tax-report-jp-nta-friendly-report): Japan-specific tax report meant to be read by tax preparers;
  * [open_positions](https://github.com/eprbell/rp2/blob/main/docs/output_files.md#open-positions-report-unrealized-gains): report on assets with non-zero crypto balance (valid for any country): unrealized gains / losses, portfolio weighting, and more.

### Spain
RP2 support for Spain includes the following features:
* Spain-specific RP2 executable: `rp2_es`.
* Accounting methods:
  * [FIFO](https://en.wikipedia.org/wiki/FIFO_and_LIFO_accounting).
* [Output generators](https://github.com/eprbell/rp2/blob/main/docs/output_files.md):
  * [rp2_full_report](https://github.com/eprbell/rp2/blob/main/docs/output_files.md#rp2-full-report-transparent-computation): comprehensive report (valid for any country), with complete transaction history, lot relationships/fractions and computation details;
  * [open_positions](https://github.com/eprbell/rp2/blob/main/docs/output_files.md#open-positions-report-unrealized-gains): report on assets with non-zero crypto balance (valid for any country): unrealized gains / losses, portfolio weighting, and more.

### USA
RP2 support for the US includes the following features:
* US-specific RP2 executable: `rp2_us`.
* Accounting methods:
  * [FIFO](https://en.wikipedia.org/wiki/FIFO_and_LIFO_accounting),
  * [LIFO](https://en.wikipedia.org/wiki/FIFO_and_LIFO_accounting),
  * [HIFO](https://en.wikipedia.org/wiki/FIFO_and_LIFO_accounting),
  * LOFO,
  * HIFO_BASIS,
  * LOFO_BASIS.
* Application of the accounting methods: [universal application](https://www.forbes.com/sites/shehanchandrasekera/2020/09/17/what-crypto-taxpayers-need-to-know-about-fifo-lifo-hifo-specific-id/) until 2024, per-wallet application from 2025 (experimental: see [below](#per-wallet-application-from-2025)). RP2 selects it automatically, and a report that needs per-wallet application also needs the `country.us` section of the [config file](input_files.md#the-config-file) (see [How Do I Use Per-Wallet Application?](user_faq.md#how-do-i-use-per-wallet-application)).
* Holding period: a gain is long-term if the asset was held more than one year ([IRC §1222](https://www.law.cornell.edu/uscode/text/26/1222)). Counting starts on the day after the acquisition and includes the day of the sale ([Publication 544](https://www.irs.gov/publications/p544), "Holding period"), so RP2 compares calendar dates: a sale is long-term only if its date is after the first anniversary of the acquisition date, and the time of day doesn't matter. E.g. a coin bought on June 17, 2024 is short-term if sold on June 17, 2025 and long-term if sold on June 18, 2025. A coin bought on March 1st, 2023 and sold on March 1st, 2024 is short-term, although the period has 366 days (because of February 29th), and a coin bought on February 29th, 2024 is long-term from March 1st, 2025. Transferred and allocated units keep their original acquisition date.
  * **Not settled**: a coin bought on February 28th and sold on February 29th of the next year (e.g. on February 28th, 2023 and February 29th, 2024). RP2 reports the sale as short-term, although it's after the anniversary, and as long-term from March 1st: for a purchase on the last day of a month it counts whole calendar months, whatever their length, here March 2023 to February 2024. That's how [Rev. Rul. 66-7](https://www.timbertax.org/research/revenuerulings/capitalgain/66-7/) and [Caspe v. United States](https://static.case.law/f2d/694/html/1116-01.html) count. But they are about the six-month holding period of their time, and no source found covers this case with the one-year period. If you have such a sale, ask a tax professional.
* [Output generators](https://github.com/eprbell/rp2/blob/main/docs/output_files.md):
  * [rp2_full_report](https://github.com/eprbell/rp2/blob/main/docs/output_files.md#rp2-full-report-transparent-computation): comprehensive report (valid for any country), with complete transaction history, lot relationships/fractions and computation details;
  * [tax_report_us](https://github.com/eprbell/rp2/blob/main/docs/output_files.md#tax-report-us-advisor-friendly-report): tax report meant to be read by tax preparers (in the format of form 8949);
  * [open_positions](https://github.com/eprbell/rp2/blob/main/docs/output_files.md#open-positions-report-unrealized-gains): report on assets with non-zero crypto balance (valid for any country): unrealized gains / losses, portfolio weighting, and more;
  * [opening_allocation](output_files.md#opening-allocation-report-unused-basis-at-the-switch): how the unused basis was assigned to the wallets on January 1st, 2025, if the report reaches it.

#### Income and Conversions
RP2 records the income of an AIRDROP, HARDFORK, INCOME, INTEREST, MINING, STAKING or WAGES in-transaction on the date of its timestamp, as its `fiat_in_with_fee`, which is also the cost basis of the coins: its amount times its spot price, plus its `fiat_fee`, unless the input gives `fiat_in_no_fee` (instead of amount times spot price) or `fiat_in_with_fee` (instead of the total). E.g. 1 coin at $100 is $100 of income, $90 with `fiat_in_no_fee` 90, $120 with `fiat_in_with_fee` 120 and $105 with `fiat_fee` 5 (see [the in-transaction table format](input_files.md#in-transaction-table-format)). So the timestamp and the values you enter decide when the income counts and how much it is (the sources are listed [below](#us-sources)):
* **Mining**: "the fair market value of the virtual currency as of the date of receipt is includible in gross income" ([Notice 2014-21](https://www.irs.gov/pub/irs-drop/n-14-21.pdf), A-8).
* **Airdrops after a hard fork**: a hard fork that gives you no new coins is not income, and new coins you receive are ordinary income ([Rev. Rul. 2019-24](https://www.irs.gov/pub/irs-drop/rr-19-24.pdf), holdings), so enter a HARDFORK in-transaction only for coins you receive. If you can't use them right away (e.g. your exchange doesn't support the new coin yet), you receive them when you acquire "the ability to transfer, sell, exchange, or otherwise dispose of" them: use that moment and its price.
* **Staking rewards**: their income is their fair market value "as of the date and time the taxpayer gains dominion and control over the validation rewards" ([Rev. Rul. 2023-14](https://www.irs.gov/pub/irs-drop/rr-23-14.pdf), holding). In the ruling's example, that's when the taxpayer has "the ability to sell, exchange, or otherwise dispose of" them.
* **Locked staking rewards**: in the facts of Rev. Rul. 2023-14, a cash-method taxpayer receives rewards that, under the protocol, can't be sold, exchanged or otherwise disposed of in any manner during a brief period ending on Date 2, and can be on Date 3: their fair market value is income on Date 3, when the taxpayer gains dominion and control. So for rewards locked like those, enter each reward with the timestamp and spot price of the moment you can sell, exchange or otherwise dispose of it. The ruling doesn't settle other cases: an accrual-method taxpayer, rights different from those of its facts, and "issues that may arise under any rules not specifically cited, such as section 83". For them, ask a tax professional.
* **Conversions**: when you exchange a coin for a different one, the holding period of the coin you receive "begins the day after they are received" ([IRS FAQ](https://www.irs.gov/individuals/international-taxpayers/frequently-asked-questions-on-digital-asset-transactions) A74). RP2 counts it from the in-transaction of the coin you receive (see [How to Handle Conversion of a Cryptocurrency to Another?](user_faq.md#how-to-handle-conversion-of-a-cryptocurrency-to-another)), so give that in-transaction the timestamp of the exchange. For the costs of an exchange and the coins that a broker withholds, see [Exchanges from 2025](#exchanges-from-2025).

#### Exchanges from 2025
How RP2 implements the US rules for crypto-to-crypto exchanges whose transactions are linked in the input (see [How to Link the Two Sides of an Exchange?](user_faq.md#how-to-link-the-two-sides-of-an-exchange)). They apply to exchanges on or after January 1, 2025 ([§1.1012-1(h)(5)](https://www.ecfr.gov/current/title-26/section-1.1012-1#p-1.1012-1(h)(5)), [(j)(6)](https://www.ecfr.gov/current/title-26/section-1.1012-1#p-1.1012-1(j)(6)) and [§1.1001-7(c)](https://www.ecfr.gov/current/title-26/section-1.1001-7#p-1.1001-7(c))), by the date in your tax time zone. For earlier exchanges, and for transactions that aren't linked, RP2 keeps the treatment of RP2 1.7.2: the fees of a purchase are part of the cost basis of the coin received, and a crypto fee is paid with units held before (the sources are listed [below](#us-sources)):
* **Costs of the exchange**: the digital asset transaction costs paid to effect an exchange of digital assets for different digital assets "are allocable exclusively to the disposition of the transferred digital assets" ([Treas. Reg. §1.1012-1(h)(2)(ii)(B)](https://www.ecfr.gov/current/title-26/section-1.1012-1#p-1.1012-1(h)(2)(ii)(B)); see also [§1.1001-7(b)(2)(ii)](https://www.ecfr.gov/current/title-26/section-1.1001-7#p-1.1001-7(b)(2)(ii))). RP2 subtracts them from the amount realized of the SELL and leaves them out of the cost basis of the BUY: the fees of the BUY (a cash fee, or a crypto fee paid with units held before), a cash fee of the SELL (`fiat_fee` with `crypto_fee` 0) and the value of the FEE transactions linked to the SELL. Coins paid as a fee are still disposed of, with their gain or loss, in the "Investment Expenses" tab of tax_report_us: only that gain or loss is a separate result, since their value is already in the proceeds of the SELL. Example: 30 ETH worth $300 exchanged for 1 BTC with a $5 fee: the ETH have an amount realized of $295, and the BTC a cost basis of $300;
* **Coins withheld by the broker**: when the broker withholds units of the coin received, for its backup withholding obligations under section 3406 or for payment of its services, you are deemed to have identified them as the units disposed of ([§1.1012-1(j)(3)(iii)](https://www.ecfr.gov/current/title-26/section-1.1012-1#p-1.1012-1(j)(3)(iii)); [IRS FAQ](https://www.irs.gov/individuals/international-taxpayers/frequently-asked-questions-on-digital-asset-transactions) A91). RP2 removes them from the units received: the BUY becomes a lot of the units kept, and the withheld units have no gain or loss (A98, and Example 5 of [§1.1001-7(b)(5)(v)](https://www.ecfr.gov/current/title-26/section-1.1001-7#p-1.1001-7(b)(5)(v)), for a service fee). The fair market value of units withheld for services is a transaction cost, allocated exclusively to the original exchange, "reducing your amount realized on the digital assets exchanged in the original transaction" (A99; [§1.1012-1(h)(2)(ii)(C)](https://www.ecfr.gov/current/title-26/section-1.1012-1#p-1.1012-1(h)(2)(ii)(C))). Backup withholding is tax withheld, not a transaction cost: the SELL doesn't change, and RP2 logs the value withheld. Example: 1 BTC worth $300 received for 30 ETH, of which the broker withheld 0.1 BTC as its fee: a lot of 0.9 BTC with a cost basis of $270, and an amount realized of $270 for the ETH;
* **Current limitations**: an exchange has one withholding purpose; the costs of an exchange can't be more than the value of its sale (RP2 stops with an error); a cash fee of a SELL that isn't linked isn't part of the gain computation yet.

#### Per-Wallet Application from 2025
How RP2 implements the US rules (the sources are listed [below](#us-sources)):
* **Wallet by wallet from 2025**: the basis rules of [Treas. Reg. §1.1012-1(j)](https://www.ecfr.gov/current/title-26/section-1.1012-1#p-1.1012-1(j)) "apply the specific identification or FIFO rules to units held within a single wallet or account" ([Rev. Proc. 2024-28](https://www.irs.gov/pub/irs-drop/rp-24-28.pdf#page=5), section 2), and they apply to "all acquisitions and dispositions of digital assets on or after January 1, 2025" ([§1.1012-1(j)(6)](https://www.ecfr.gov/current/title-26/section-1.1012-1#p-1.1012-1(j)(6))). RP2 uses universal application until 2024 and per-wallet application from 2025. A per-wallet history before 2025 is not supported.
* **The switch**: "as of January 1, 2025" means "immediately after the close of the taxpayer's day on December 31, 2024" ([Rev. Proc. 2024-28](https://www.irs.gov/pub/irs-drop/rp-24-28.pdf#page=8), section 3.10), so the `timezone` field of the `country.us` section is your time zone. RP2 uses it for every date, also before 2025. Without it, a report that ends before 2025 takes the date of each transaction from its timestamp, in the time zone of the timestamp, and RP2 warns that dates near midnight can differ from yours (e.g. `2024-01-01T03:00:00Z` is on December 31st, 2023 in New York). Form 1099-DA reports the date of a sale without a time zone ([Instructions for Form 1099-DA](https://www.irs.gov/instructions/i1099da), box 1e), so a broker's dates near midnight can differ from RP2's.
* **Opening allocation**: RP2 implements the "global allocation" of Rev. Proc. 2024-28 ([section 5.02(2)(b)](https://www.irs.gov/pub/irs-drop/rp-24-28.pdf#page=12)): a rule that orders the unused basis and assigns it to the wallets (`unused_basis_allocation_method` and `unused_basis_allocation_wallet_order`). The safe harbor applies to each type of digital asset separately ([section 4.01(4)](https://www.irs.gov/pub/irs-drop/rp-24-28.pdf#page=9)), so the rule can be overridden for each coin. Each allocated unit keeps its original basis and acquisition date ([sections 3.03](https://www.irs.gov/pub/irs-drop/rp-24-28.pdf#page=6) and [3.04](https://www.irs.gov/pub/irs-drop/rp-24-28.pdf#page=7)). The "specific unit allocation" (section 5.02(2)(a)) and importing an allocation made elsewhere are not supported. RP2 can't check these requirements, which depend on your records:
  * the global allocation method must be described in your books and records before January 1, 2025 ([section 5.02(5)(a)](https://www.irs.gov/pub/irs-drop/rp-24-28.pdf#page=14)): configure the rule you recorded then;
  * the allocation must be completed before the later of the first sale, disposition or transfer of the coin on or after January 1, 2025 and the due date (with extensions) of your 2025 return ([sections 5.02(4)](https://www.irs.gov/pub/irs-drop/rp-24-28.pdf#page=13) and [5.02(5)(b)](https://www.irs.gov/pub/irs-drop/rp-24-28.pdf#page=14)). Until then, the units held since before 2025 can be specifically identified only with a standing order ([section 5.02(5)(c)](https://www.irs.gov/pub/irs-drop/rp-24-28.pdf#page=14));
  * you must keep records of the units in each wallet and of the unused basis (units, original cost basis and acquisition date), and the allocation is irrevocable ([section 4.02(4)-(6)](https://www.irs.gov/pub/irs-drop/rp-24-28.pdf#page=10));
  * the safe harbor covers how the unused basis is allocated, not its amount, which must be substantiated separately ([section 5.04](https://www.irs.gov/pub/irs-drop/rp-24-28.pdf#page=16)). RP2 computes the unused basis from your transactions, so it's only as accurate as your input, and checks that the allocated pieces get all of it, like all its units.
* **Transfers between your wallets**: they aren't taxable, "except to the extent of any digital assets you use, or are withheld, to pay for transaction services to effect the transfer" ([IRS FAQ](https://www.irs.gov/individuals/international-taxpayers/frequently-asked-questions-on-digital-asset-transactions) A81), and those units are disposed of, with a gain or loss (A97): RP2 reports the fee as a disposal. A fee for a transfer between your own wallets is not a digital asset transaction cost (A53), so RP2 doesn't add it to the basis of the units that arrive. Without a specific identification, units are disposed of in order of time from the earliest acquisition date, and the date units were transferred into the wallet, or into the custody of the broker, is disregarded ([§1.1012-1(j)(1)](https://www.ecfr.gov/current/title-26/section-1.1012-1#p-1.1012-1(j)(1)) and [(j)(3)(i)](https://www.ecfr.gov/current/title-26/section-1.1012-1#p-1.1012-1(j)(3)(i))): RP2's per-wallet FIFO orders lots by their original acquisition date.
* **LIFO, HIFO, LOFO, HIFO_BASIS and LOFO_BASIS** select specific units, which needs an identification no later than the date and time of the sale, disposition or transfer: on your books and records for units not held by a broker ([§1.1012-1(j)(2)](https://www.ecfr.gov/current/title-26/section-1.1012-1#p-1.1012-1(j)(2))), to the broker for units held by a broker, e.g. with a standing order ([(j)(3)(ii)](https://www.ecfr.gov/current/title-26/section-1.1012-1#p-1.1012-1(j)(3)(ii))). For units held by a broker, [Notice 2025-7](https://www.irs.gov/pub/irs-drop/n-25-07.pdf) and [Notice 2026-20](https://www.irs.gov/pub/irs-drop/n-26-20.pdf) also accept an identification (or a standing order) on your own books and records, from January 1, 2025 through December 31, 2026, under their conditions: with the safe harbor of Rev. Proc. 2024-28, only after its requirements are met (Notice 2026-20, section 4.04). The notices don't postpone per-wallet application. RP2 can't make an identification after the fact: the method you configure must be the one you identified at the time. Some IRS texts describe an order by highest basis (e.g. [Rev. Proc. 2024-28](https://www.irs.gov/pub/irs-drop/rp-24-28.pdf#page=12), section 5.02(2)(b) and its Example 4): RP2's `hifo` and `lofo` sort lots by spot price and `hifo_basis` and `lofo_basis` by cost basis per unit (see [Accounting Methods](#accounting-methods)), so configure the one that matches the rule you recorded.
* **What a wallet is**: "a means of storing, electronically or otherwise, a user's private keys to digital assets held by or for the user", and a digital asset is held in a wallet if the wallet "stores the private keys necessary to transfer control" of it, including assets at addresses generated by the wallet and in its sub-ledger accounts ([Treas. Reg. §1.6045-1(a)(25)](https://www.ecfr.gov/current/title-26/section-1.6045-1#p-1.6045-1(a)(25)), (i) and (iv); see also [IRS FAQ](https://www.irs.gov/individuals/international-taxpayers/frequently-asked-questions-on-digital-asset-transactions) A54). Enter each wallet or account as its own exchange/holder pair (see [What Counts as a Wallet?](user_faq.md#what-counts-as-a-wallet)).
* **Current limitations**:
  * the reports don't distinguish covered from noncovered assets, which is needed to reconcile with Form 1099-DA and to fill the Form 8949 boxes;
  * a broker's Form 1099-DA can order the units transferred into your account differently from RP2: without an identification, a broker generally reports first the sale of the earliest units, and unless it takes into account the acquisition information you give it, it treats units transferred in as acquired at the date and time of the transfer; the 2027 instructions add that a broker without adequate records of the transfer-in dates, and without acquisition information from you that it takes into account, reports first the units it didn't acquire for you (Instructions for Form 1099-DA, box 1g: [2026](https://www.irs.gov/pub/irs-prior/i1099da--2026.pdf) and [2027](https://www.irs.gov/instructions/i1099da) editions; the transfer-in date is in box 12b). RP2 orders units by their original acquisition date, as the rule for your own records does ([§1.1012-1(j)(1)](https://www.ecfr.gov/current/title-26/section-1.1012-1#p-1.1012-1(j)(1))), so its lots can differ from the broker's: an identification made to the broker, or a standing order, can avoid the difference;
  * RP2 applies the accounting method of each year to every wallet. When the relief of Notice 2026-20 ends (after December 31, 2026), the identification of units held by a broker must again be made to the broker, or with a standing order, and if a broker offers only one method of making a specific identification, "such method is treated as a standing order or instruction" ([§1.1012-1(j)(3)(ii)](https://www.ecfr.gov/current/title-26/section-1.1012-1#p-1.1012-1(j)(3)(ii))): you can then be bound to different methods in different accounts, which one method per year can't express;
  * transfers between holders are treated as transfers between wallets (the lots keep their basis), not as gifts.

#### US Sources
Checked on November 3, 2026 (the sources of [Income and Conversions](#income-and-conversions) on November 4, 2026, those of [Exchanges from 2025](#exchanges-from-2025) on December 9, 2026, Rev. Rul. 66-7 and Caspe v. United States on December 23, 2026, and Rev. Rul. 2023-14, §1.1012-1(j)(3)(ii) and the Instructions for Form 1099-DA again on December 23, 2026), with the date of each source:
* [Treas. Reg. §1.1012-1(j)](https://www.ecfr.gov/current/title-26/section-1.1012-1#p-1.1012-1(j)) and [§1.6045-1(a)(25)](https://www.ecfr.gov/current/title-26/section-1.6045-1#p-1.6045-1(a)(25)): added by T.D. 10000, published on July 9, 2024. §1.1012-1(j) applies to acquisitions and dispositions on or after January 1, 2025.
* [Treas. Reg. §1.1012-1(h)](https://www.ecfr.gov/current/title-26/section-1.1012-1#p-1.1012-1(h)): applies to acquisitions and dispositions of digital assets on or after January 1, 2025 ((h)(5)). [§1.1001-7](https://www.ecfr.gov/current/title-26/section-1.1001-7): T.D. 10000 (89 FR 56543, July 9, 2024), applies to sales, exchanges and dispositions of digital assets on or after January 1, 2025 ((c)).
* [Rev. Proc. 2024-28](https://www.irs.gov/pub/irs-drop/rp-24-28.pdf): released on June 28, 2024 (2024-31 I.R.B. 326). It covers the allocation as of January 1, 2025 of units acquired before that date.
* [Notice 2025-7](https://www.irs.gov/pub/irs-drop/n-25-07.pdf): 2025-5 I.R.B. 524 (January 27, 2025), relief for 2025. [Notice 2026-20](https://www.irs.gov/pub/irs-drop/n-26-20.pdf): 2026-15 I.R.B. 800 (April 6, 2026), extends the relief through December 31, 2026.
* [IRS FAQ on digital asset transactions](https://www.irs.gov/individuals/international-taxpayers/frequently-asked-questions-on-digital-asset-transactions): answers 53, 54, 74, 81 and 97 added on December 15, 2025, and answers 91, 98 and 99 (page updated on June 29, 2026).
* [Notice 2014-21](https://www.irs.gov/pub/irs-drop/n-14-21.pdf): 2014-16 I.R.B. 938 (April 14, 2014).
* [Rev. Rul. 2019-24](https://www.irs.gov/pub/irs-drop/rr-19-24.pdf): 2019-44 I.R.B. 1004 (October 28, 2019).
* [Rev. Rul. 2023-14](https://www.irs.gov/pub/irs-drop/rr-23-14.pdf): 2023-33 I.R.B. 484 (August 14, 2023).
* [IRC §1222](https://www.law.cornell.edu/uscode/text/26/1222) and [Publication 544](https://www.irs.gov/publications/p544) (2025 edition, page updated on April 30, 2026).
* [Rev. Rul. 66-7](https://www.timbertax.org/research/revenuerulings/capitalgain/66-7/): 1966-1 C.B. 188, for dispositions after April 10, 1966. The link is a copy at National Timber Tax, which wasn't compared with the Cumulative Bulletin. The IRS cites the ruling in [Rev. Rul. 99-5](https://www.irs.gov/pub/irs-drop/rr-99-5.pdf) and [Rev. Rul. 99-6](https://www.irs.gov/pub/irs-drop/rr-99-6.pdf), for the start of the holding period.
* [Caspe v. United States](https://static.case.law/f2d/694/html/1116-01.html): 694 F.2d 1116 (8th Cir., December 10, 1982).
* Instructions for Form 1099-DA: [2026 edition](https://www.irs.gov/pub/irs-prior/i1099da--2026.pdf) and [2027 edition](https://www.irs.gov/instructions/i1099da) (page updated on December 15, 2026).
