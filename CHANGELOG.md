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

# RP2 Change Log

# Unreleased
* Per-wallet application (US, from 2025, experimental: see the notice for US taxpayers in README.md): from January 1st, 2025, `rp2_us` computes each sale and transfer with the lots of its own wallet (an exchange and holder pair), as Treas. Reg. §1.1012-1(j) requires, instead of the lots of all wallets (universal application, which RP2 still uses before 2025 and in the other countries). At the switch, the lots that universal application hasn't used up are assigned to the wallets that hold the coin with a "global allocation" rule of Rev. Proc. 2024-28: an accounting method that sorts the lots and the order in which the wallets are filled, each up to its balance, given with the new `unused_basis_allocation_method` and `unused_basis_allocation_wallet_order` fields of the new `country.us` section of the config file (they can be overridden for each coin, and are needed only if more than one wallet holds the coin). After the switch, a transfer moves the selected lots to the destination wallet, with their cost basis and acquisition date, and a wallet can't sell or send more than it holds, even if other wallets have the coin. A report that uses per-wallet application needs the `timezone` field of the same section (see the US time zone entry below). The new opening allocation report (`opening_allocation`, one of the default reports in the US) shows how the lots were assigned at the switch. See [How Do I Use Per-Wallet Application?](https://github.com/eprbell/rp2/blob/main/docs/user_faq.md#how-do-i-use-per-wallet-application), [the config file](https://github.com/eprbell/rp2/blob/main/docs/input_files.md#the-config-file), [USA](https://github.com/eprbell/rp2/blob/main/docs/supported_countries.md#per-wallet-application-from-2025) and [the opening allocation report](https://github.com/eprbell/rp2/blob/main/docs/output_files.md#opening-allocation-report-unused-basis-at-the-switch).
* US holding period: a gain is long-term only if the coin is sold after the first anniversary of its purchase date (held more than 1 year, IRC §1222, counting from the day after the purchase and including the day of the sale, as in IRS Publication 544). RP2 1.7.2 counted 365 days of 24 hours instead, so some sales it reported as long-term are now short-term, also in years before 2025: sales on the anniversary date and, when February 29th is in between, on the day before it. E.g. a coin bought on March 1st, 2023 and sold on March 1st, 2024 is short-term. A coin bought on February 28th and sold on February 29th of the next year is short-term too (long-term from March 1st), but the sources don't settle that case (see [USA](https://github.com/eprbell/rp2/blob/main/docs/supported_countries.md#usa)). Other countries are unchanged.
* US time zone: with the `timezone` field of the `country.us` config section (required for per-wallet application, from 2025), RP2 computes every date and year in that time zone, also in years before 2025: tax years, holding periods, the `-f` and `-t` filters and report dates. So a transaction near midnight can move to another day or year: e.g. with `America/New_York`, a sale at `2024-01-01T03:00:00Z` moves to December 31st, 2023. Without the field, the date of a transaction is the date of its timestamp, as in RP2 1.7.2. See [How Do I Use Per-Wallet Application?](https://github.com/eprbell/rp2/blob/main/docs/user_faq.md#how-do-i-use-per-wallet-application).
* Dependencies: RP2 requires the `tzdata` package (2024.1 or later), which is installed with it: where the system has no time zone database (e.g. on Windows), RP2 reads the time zone of the `timezone` field from it.
* Full report: with `-f`, a lot bought before the start date has no row in the In-Out sheet, so its cells have no link. RP2 1.7.2 could link them to a wrong row of the In-Out sheet, when a transaction of another asset was in the same row of its own sheet in the input file.
* Reports: a transaction without unique id is named by its row in the input file (e.g. `row 4 of the B1 input sheet`) in the Unique Id cells of the full report (taxable event and acquired lot of the Gain / Loss Detail table, linked to the In-Out sheet as before) and of the US and Irish tax reports, with or without `-f`: RP2 1.7.2 left these cells empty. The crypto fee of a purchase without unique id, which RP2 models as an out-transaction of its own, is named after the purchase (e.g. `crypto fee of row 4 of the B1 input sheet`). With per-wallet application, a lot that RP2 creates in a wallet is named after the transfer or the lot it comes from: if that has no unique id, after its row (e.g. `lot -1 of the transfer in row 11 of the B1 input sheet`, instead of `lot /-1`), in the descriptions of the reports and in errors. `AbstractTransaction.get_name()` gives these names. The Spanish reports translate them (e.g. `fila 4 de la hoja de entrada B1`), and the other languages write them in English.
* Full report: with `-f`, a year whose taxable events are all before the start date has a Summary row (the Summary has whole years) but no row in the Tax sheet, so its Summary row has no link. RP2 1.7.2 stopped with `KeyError: _AssetAndYear(...)`: e.g. buy on 2024-01-10, sell on 2024-03-01 and run with `-f 2024-06-01`.
* Accounting methods: the methods of the `accounting_methods` section of the configuration file must be accounting methods of the country, like the method given with `-m`. RP2 1.7.2 accepted any accounting method there: e.g. `rp2_es` with `2024 = hifo` used HIFO, although the Spanish plugin only accepts FIFO. RP2 now stops with an error before computing anything.
* Reports: an `accounting_methods` section with a single entry, for any year (e.g. `2010 = fifo`), gives the reports of that method, with its name in the file names and in the Accounting Method cell of the legend. RP2 1.7.2 computed the taxes and then stopped with `KeyError: 1970` before writing any report.
* Reports and log: with several entries in the `accounting_methods` section, the Accounting Method cell of the legend and the log show the years in which each method is used, in order: e.g. `2024 = fifo` and `2026 = hifo` give `2024-2025: FIFO, 2026+: HIFO`. RP2 1.7.2 labeled each range with the method of its end year, started it in 1970 and followed the order of the configuration file: `1970->2024:FIFO, 2024->2026:HIFO`. The results don't change.
* Accounting methods: a transaction that needs the accounting method of its year, in a year before the first entry of the `accounting_methods` section, stops RP2 before any computation, with an error that names its row and the first year of the section: an out-transaction (e.g. a sale), a transfer with a fee (the fee is a disposal) and, with per-wallet application, every transfer. RP2 1.7.2 stopped during the computation with `Internal error: no accounting method assigned for year ...`. Purchases, income and, before per-wallet application, transfers without a fee need no method, as in RP2 1.7.2.
* Open Positions report: the price formulas of the Asset and Asset - Exchange sheets (the Input Price column) had no closing parenthesis, e.g. `=IF(VLOOKUP(A4;$Input.A:B;2;0)="Enter asset value";"See Input tab";VLOOKUP(A4;$Input.A:B;2;0)`. LibreOffice adds it when it opens the file, so the values it shows don't change, but the formulas weren't valid and other programs don't have to repair them. RP2 1.7.2 has the same issue.
* Reports: text from the input (asset, exchange and holder names, IDs, notes) is always written as text. RP2 1.7.2 wrote any text that starts with `=` as a formula: e.g. a note `=1+1` showed 2, and a note `=HYPERLINK("https://example.com/";"click")` was a link to that site. Report generators that derive from `AbstractODSGenerator` now write their formulas as `Formula` objects (see [README.dev.md](https://github.com/eprbell/rp2/blob/main/README.dev.md#adding-a-new-report-generator)).
* Open Positions report: the total rows of each holder add up the rows of that holder, which the formula lists, so no holder name is compared. RP2 1.7.2 used the holder name as a SUMIF criterion, so in LibreOffice the total of a holder named `Bob*` also counted the rows of `Bobby`, the total of `>0` was 0 ("greater than 0") and a quote in a name (`A"B`) broke the formula. Totals of other names don't change.
* Open Positions report: the Input Price of each row is the price cell of its asset in the Input sheet. RP2 1.7.2 looked the asset up by name (`VLOOKUP`), and the lookup read the name as a pattern: e.g. in LibreOffice an asset named `B~1` got the price of `B1`, and `B*` the price of another asset whose name starts with B (Excel reads `*` and `?` as wildcards too).
* Open Positions report: a report without open positions (e.g. after everything was sold) has no Grand Total rows. RP2 1.7.2 wrote them, with sums over a reversed range that includes the total row itself (`=SUM(E$4:E$3)`), which LibreOffice shows as `Err:522`.
* Full report and Japanese tax report: links and references to the sheets of an asset use the names that the sheets have, and text from the input in a link (e.g. an ID with a quote) is escaped. RP2 1.7.2 wrote the asset name in them as it is, but ezodf replaces quotes with spaces in sheet names: for an asset `B'1"x`, whose sheets are "B 1 x In-Out" and "B 1 x Tax", the links of the full report to them and the references of the Japanese tax report to its sheets showed an error in LibreOffice (Err:508, Err:509). Reports of other assets don't change.
* Full report and Japanese tax report: each asset has sheets of its own, also when two assets of the report would have sheets with the same name, because sheet names can't have quotes (ezodf replaces them with spaces) and LibreOffice compares them ignoring case: the asset that comes later in sorted order (by character code) has a number in the names of its sheets, e.g. with the assets `B 1` and `B'1`, the sheets of `B'1` are "B 1 (2) In-Out" and "B 1 (2) Tax" in the full report and "B 1 (2)_2024" in the Japanese tax report (see [output files](https://github.com/eprbell/rp2/blob/main/docs/output_files.md#rp2-full-report-transparent-computation)). RP2 1.7.2 gave both assets the same sheet names: each report had two sheets named "B 1 In-Out", "B 1 Tax" or "B 1_2024". RP2 stops with an internal error instead of saving a report with two sheets of the same name. Reports of other assets don't change.
* Transfers: the fee of a transfer (`crypto_sent` - `crypto_received`) is a disposal also when its value rounds to zero at RP2's precision (13 decimals), so the cost basis of its coins is a loss. E.g. 2 coins bought at $100,000 each, then 1 sent when it's worth $0.00000000001, with a fee of 0.004 coins: the fee is worth $0.00000000000004 and its coins cost $400, a $400 loss, and the 1.996 coins left cost $199,600. RP2 1.7.2 didn't count such a fee: the loss wasn't reported, its cost basis went to the coins still held ($200,000 for the 1.996 coins), and when no wallet held the coin anymore the Open Positions report stopped with `KeyError`, in every country. A fee of fewer coins than RP2's precision (e.g. 0.00000000000004 coins, which only the Python API accepts: the input parser reads 11 decimals) is zero, whatever its value: the transfer has no fee and isn't taxable. RP2 1.7.2 made such a transfer taxable when the fee was worth something (e.g. $0.000000004 at $100,000), but computed no gain or loss for it.
* Japanese tax report: a transfer fee worth less than RP2's precision in yen (13 decimals), e.g. a fee in a token whose price collapsed, is listed as sold for ¥0. RP2 1.7.2 stopped with `ValueError: invalid value: None`.
* Sales: when the input states `crypto_out_with_fee` and it differs from `crypto_out_no_fee` + `crypto_fee` (e.g. because of exchange rounding), the account balances (e.g. Account Balances in the full report) take `crypto_out_with_fee` units, like the gain/loss computation, and the warning about the difference compares the units at RP2's precision (13 decimals). RP2 1.7.2 subtracted `crypto_out_no_fee` + `crypto_fee` from the balances and compared the units with 2 decimals: e.g. after buying 2 coins and selling 1 with a fee of 0.01 and a `crypto_out_with_fee` of 1.01000001, the balance was 0.99 while the lots held 0.98999999, without a warning.
* Balances: a wallet can't send or sell more than it holds by more than RP2's precision (13 decimals), in every year: e.g. after buying 1 coin, a transfer of 1.00000000004 coins stops RP2 with an error that names the transfer (`... went negative (-4E-11) on the following transaction: ...`), unless `-n` allows negative balances (before the switch to per-wallet application: a report that reaches the switch stops if a wallet holds less than nothing then). RP2 1.7.2 compared the balances with 10 decimals and accepted such a transfer: since the input parser reads 11 decimals, this changes only transfers and sales of 0.00000000001 to 0.00000000004 coins more than the wallet holds in the spreadsheet (see the next entry).
* Amounts: a wallet that the spreadsheet empties is empty for RP2 too (see [amounts](https://github.com/eprbell/rp2/blob/main/docs/input_files.md#amounts)). RP2 reads amounts with 11 decimals, so the rounded amounts of such a wallet may not add up to zero: this can happen with amounts of more than 11 decimals (e.g. ETH) and, because a spreadsheet cell has a limited number of digits, with large ones (from about 65,000 coins: e.g. `1234567.123456` USDC is read as 1234567.12345599988). RP2 now corrects the rounding of the transfer, sale or fee that empties the wallet, and the log names it: e.g. after buying `0.1234567890136` and `0.2345678901236` ETH, read as 0.12345678901 and 0.23456789012, a sale of everything, `0.3580246791372` ETH, is read as 0.35802467913. RP2 1.7.2 read it as 0.35802467914 and stopped with `Total in-transaction crypto value < total taxable crypto value`. A transfer or sale of more than the wallet holds in the spreadsheet is still an error.
* Transfers to the same wallet: a wallet must hold what it sends also when it sends to itself (the same exchange and holder), before the switch to per-wallet application as after it: e.g. a wallet that holds 1 coin and sends 5 to itself with a fee of 0.01 (it receives 4.99) stops RP2 with an error that names the transfer (`... went negative (-4...) on the following transaction (a transfer to the same wallet, ...)`), unless `-n` allows negative balances. RP2 1.7.2 checked only the net change of such a transfer (-0.01): it accepted it and disposed of the fee only.
* Accounting method plugins: HIFO, LOFO and LIFO return a `FeatureSortKey`, built with `get_lot_sort_key()` (see [README.dev.md](https://github.com/eprbell/rp2/blob/main/README.dev.md#adding-a-new-accounting-method)), instead of an `AcquiredLotSortKey`. Lots that tie on the method's key (e.g. on price with HIFO) are taken by the acquisition date and the input row of their original lot, also when per-wallet application moved them to another wallet. Universal application gives the same results as RP2 1.7.2, and plugins that return an `AcquiredLotSortKey` still work.
* Accounting method plugins: a chronological plugin that takes the newest lot first (`lot_candidates_order()` returns `AcquiredLotCandidatesOrder.NEWER_TO_OLDER`, see [README.dev.md](https://github.com/eprbell/rp2/blob/main/README.dev.md#adding-a-new-accounting-method)) left out the oldest lot that still had coins once a newer lot was used up, so RP2 stopped with "Total in-transaction crypto value < total taxable crypto value" when that lot was needed (RP2 1.7.2 too). Example: lots 1, 2 and 3 of one coin each and three sales of one coin: the third sale found no lot. Such a plugin now takes the lots newest first, as the built-in LIFO does. The built-in methods weren't affected: FIFO takes the lots oldest first, and LIFO is feature-based.
* Accounting methods: new `hifo_basis` and `lofo_basis` methods (US only), which sort lots by cost basis per unit (`fiat_in_with_fee` / `crypto_in`, with purchase fees), for sales, transfers and the allocation at the switch. `hifo` and `lofo` don't change: they sort lots by `spot_price`, which purchase fees don't affect (see [Accounting Methods](https://github.com/eprbell/rp2/blob/main/docs/supported_countries.md#accounting-methods)).
* Country plugins: `AbstractCountry` has five new methods (see [README.dev.md](https://github.com/eprbell/rp2/blob/main/README.dev.md#adding-support-for-a-new-country)), and two more for linked exchanges (see below). `get_transfer_fee_treatment()` states how the country treats the fee of a transfer between the taxpayer's own wallets: every country plugin must implement it, and RP2's plugins return `TransferFeeTreatment.DISPOSAL`, the treatment of RP2 1.7.2. `get_application_policy()` returns the application modes (universal or per-wallet) that the country allows in each year: universal application in every year by default. `get_per_wallet_policy()` returns the rules of per-wallet application in the country (the allocation rule at the switch and the order of the lots in a wallet): a country whose application policy allows per-wallet application must implement it, and RP2 stops with an error instead of applying the US rules to it. `is_long_term_capital_gain()` says whether a gain is long-term, from the acquisition and disposal timestamps: by default when at least `get_long_term_capital_gain_period()` days of 24 hours passed, as in RP2 1.7.2 (the US plugin compares calendar dates, see the US holding period entry above). `get_missing_tax_timezone_warning()` returns the warning that RP2 logs when no tax time zone is configured: none by default. RP2 checks a country plugin when it starts, before reading the input: a plugin without a method it must implement (e.g. a plugin written for RP2 1.7.2, without `get_transfer_fee_treatment()`), or with a method that returns something else than documented, stops RP2 with an error that names the method. Before, such a plugin ran until the method was needed (e.g. its first transfer with a fee), then stopped with `NotImplementedError` or `AttributeError`.
* Staking: an in-transaction of type STAKING must have a positive `crypto_in`, like the other in-transactions, and a staking loss is an out-transaction of type STAKING (see [How to Handle Losses from Staking?](https://github.com/eprbell/rp2/blob/main/docs/user_faq.md#how-to-handle-losses-from-staking)). This corrects the 1.6.0 entry "added negative staking (#119)": RP2 1.6.0 to 1.7.2 read a STAKING in-transaction with a negative or zero `crypto_in`, but the tax computation didn't support it and stopped with an error that didn't name the row (`Parameter 'taxable_event_amount' has non-positive value -1.00000000000`, or `Parameter 'crypto_amount' has zero value`). Now RP2 stops when it reads the row, with an error that names it: e.g. `the STAKING in-transaction in row 4 of the B1 input sheet (unique id s1) has crypto_in -1, which is not supported: an in-transaction must add units. Record a staking loss as an out-transaction of type STAKING`.
* Report end: RP2 logs the end of the report and where it comes from: the `-t` date or, without it, the last transaction of the assets of the report (with `-a`, of the selected asset only). With `-a` and without `-t`, if the report ends before the start of per-wallet application (2025 in the US) while the asset still holds units, RP2 warns that the report uses universal application only: a report of all the assets, or one with `-t`, can reach the switch.
* Reports: a run writes its reports in a temporary directory inside the output directory, and moves them into the output directory only when all of them are written: if a report can't be created or saved, the reports of the earlier run stay as they were (see [output files](https://github.com/eprbell/rp2/blob/main/docs/output_files.md#introduction)). RP2 1.7.2 deleted each report of the earlier run before creating its replacement, so a failure lost it, and a failure in a later report left a mix of old and new reports. A run that ends abruptly (e.g. it's killed) while it moves its reports leaves its temporary directory, which can contain the only copy of the reports it had replaced: see the same page before you delete it. The opening allocation report is never deleted or overwritten: the one of an earlier run is renamed with the time it was written (see [Opening Allocation Report](https://github.com/eprbell/rp2/blob/main/docs/output_files.md#opening-allocation-report-unused-basis-at-the-switch)). Runs that use the same output directory move their reports into it one at a time, with the lock file `.rp2_publish.lock`. Report generators can name the files to keep with `AbstractReportGenerator.get_kept_output_file_paths()`.
* Command line: `-p` is a prefix of the file names and can't contain `/`, `\` or `:`: use `-o` for the output directory. RP2 1.7.2 accepted a directory there (e.g. `-p reports/2025_`), and the reports went to that directory inside the output directory, if it existed. On Windows `:` names a drive or a stream of a file: e.g. with the output directory on drive D, `-p C:x_` put the reports in the current directory of drive C. The report generators check the prefix too, and that each report is written directly in the output directory.
* Configuration: the `generators` field of the `general` section selects the reports (see [input files](https://github.com/eprbell/rp2/blob/main/docs/input_files.md#the-config-file)): a run replaces only the reports of the generators that it runs, and the reports of the other generators in the output directory, the opening allocation report included, stay as they were. RP2 1.7.2 looked for a section named `generators` instead, so the field was ignored and every report of the country was generated. A generator can be named as in the defaults of the country (e.g. `us.tax_report_us`) or by its short name (e.g. `tax_report_us`), and an unknown name is an error that lists the available ones. The `general` section can't contain fields other than `assets`, `exchanges`, `holders` and `generators`: RP2 1.7.2 ignored them, e.g. a misspelled `generatorz`.
* Timestamps: the same input gives the same instant on every computer and on every day (see [timestamps](https://github.com/eprbell/rp2/blob/main/docs/input_files.md#timestamps)). A timestamp needs a date with year (four digits), month and day, a time, and a time zone at the end, right after the time: a numeric offset (e.g. `+05:30`, `+5:30`, `-0500` or `+05`), `Z`, `UTC` or `GMT`. The time has hours and minutes with a colon (e.g. `11:15`; a missing second is 0) or, right after a `T`, an ISO 8601 time with or without colons, in which the minutes can be left out too (e.g. `20240101T120000Z`, or `2024-01-01T12Z` for 12:00). Each accepted timestamp gives the instant that RP2 1.7.2 gave. These forms, which RP2 1.7.2 read, are now rejected, with an error that says what to write instead:
  * forms whose meaning depended on the computer or on the day: a time zone abbreviation, which RP2 1.7.2 read as the computer's own time zone when they matched (e.g. `2024-12-31 23:30:00 CST` was at UTC-6 on a computer set to Chicago time and at UTC+8 on one set to Shanghai time), a time zone name with an offset (RP2 1.7.2 read `GMT+3` as UTC-03:00; `UTC+00:00` is rejected too), two time zones (RP2 1.7.2 kept the last one), and a date without year, month or day, or with a two-digit year (RP2 1.7.2 took the missing part, or the century, from the day it ran: e.g. `Jan 2025 00:00:00Z` was January 8th or 9th);
  * forms in which RP2 can't find the time, or the time zone right after it: a time without a colon, other than right after `T` (e.g. `2024-01-01 1200Z`, `2024-01-01 12 PM +00:00` or `2024-01-01 12h30 +00:00`), a time zone that isn't right after the time (e.g. `Mon Jan 1 10:00:00 UTC 2024`, the output of the Unix `date` command: write `Mon Jan 1 2024 10:00:00 UTC`) and text after the time zone (e.g. `2024-01-01 10:00:00 +01:00 (CET)`).
* Input: a table without a header row stops RP2 with an error that names the row, also when its first transaction has an error of its own (e.g. a STAKING with a negative amount, or a timestamp with a two-digit year): the row after the table keyword is a transaction when its amounts or price are numbers (see [the input spreadsheet](https://github.com/eprbell/rp2/blob/main/docs/input_files.md#the-input-spreadsheet)). RP2 1.7.2 took such a transaction for the header row and skipped it without a message.
* Tax time zone: the log names the tax time zone and where its data comes from (the system database or the tzdata package, with its version), or says that there is none: then the date of each transaction is the date of its timestamp, in the time zone of the timestamp. `rp2_us` also warns then, since dates near midnight can differ from the taxpayer's (`AbstractCountry.get_missing_tax_timezone_warning()`).
* Linked exchanges: new optional input columns link the two sides of a crypto-to-crypto exchange: `exchange_out_asset` and `exchange_out_unique_id` on the BUY of the coin received (and on FEE out-transactions paid to effect the exchange) name the SELL of the coin given, and `withholding` (`service_fee` or `backup_withholding`) says that the broker withheld the `crypto_fee` units of the BUY from the units received (see [How to Link the Two Sides of an Exchange?](https://github.com/eprbell/rp2/blob/main/docs/user_faq.md#how-to-link-the-two-sides-of-an-exchange)). RP2 checks the links and stops with an error that names the rows if one is wrong, and with these columns it reads the sheets of all the assets, also with `-a`. Inputs without these columns give the same results as before.
* US exchanges from 2025: for an exchange whose transactions are linked, on or after January 1, 2025, the costs of the exchange (the fees of the purchase, a cash fee of the sale and the linked FEE transactions) reduce the amount realized of the sale instead of being part of the cost basis of the coin received, and units withheld by the broker are units received, with no gain or loss: withheld as a service fee, their value is a cost of the exchange; withheld for backup withholding, it's tax withheld, which RP2 logs (see [Exchanges from 2025](https://github.com/eprbell/rp2/blob/main/docs/supported_countries.md#exchanges-from-2025)). E.g. 30 ETH worth $300 exchanged for 1 BTC with a $5 fee: the ETH have $295 of proceeds and the BTC a cost basis of $300, where RP2 1.7.2 gave the BTC a cost basis of $305. RP2 1.7.2 also treated withheld units as a fee paid with older units, with a gain or loss. Before 2025, and in other countries, linked exchanges give the results of RP2 1.7.2, and RP2 warns that a withholding has no effect.
* Country plugins: `AbstractCountry` has two new methods for linked exchanges, `get_exchange_cost_treatment()` and `get_withholding_treatment()`, which keep the treatment of RP2 1.7.2 by default (see [README.dev.md](https://github.com/eprbell/rp2/blob/main/README.dev.md#adding-support-for-a-new-country)).
* Python API: code that uses RP2 as a library may need changes. Removed from `rp2.accounting_engine`: the methods `get_next_taxable_event_and_amount()` and `get_acquired_lot_for_taxable_event()` of `AccountingEngine`, the `TaxableEventAndAcquiredLot` tuple that they returned, and the `TaxableEventsExhaustedException` and `AcquiredLotsExhaustedException` that they raised. `AccountingEngine.initialize()` doesn't take the taxable events anymore, only the acquired lots (and optionally the units left in lots that are partly used). To compute the taxes of an asset use `compute_tax()` of `rp2.tax_engine`, whose parameters are the same as in RP2 1.7.2. To take the lots of one taxable event use `AccountingEngine.take()`, after `initialize()`: e.g. with FIFO, after a purchase of 1 coin (lot i1) and one of 2 coins (lot i2), it takes 1 coin of i1 and 1 coin of i2 for a sale of 2 coins. `get_in_out_sheet_name()` and `get_tax_sheet_name()` of the full report generator, and `get_tax_sheet_name()` of the Japanese tax report generator, can't be called on the class anymore, only on the generator object after its `generate()`, because the names now depend on the assets of the report (see the entry above about the sheets of each asset).

# 1.7.2
* Added new LOST transaction type to model losses from bankruptcy, theft, etc.
* Added LOFO accounting method (lowest in, first out)
* misc improvements to documentation

# 1.7.1
* added generic country plugin (for use in countries that don't have country-specific support yet)
* various improvements to documentation

# 1.6.0
* optimized FIFO accounting from quadratic to linear (#115)
* optimized LIFO and HIFO accounting from quadratic to m*log(n) (#116)
* added support for Ireland (#122)
* added negative staking (#119)
* fixed negative balance bug (#113)
* reworked country-specific documentation: added dedicated page with country-specific information (see docs/supported_countries.md)

## 1.5.1
* re-enabled LIFO and HIFO accounting methods (see discussion at #79)
* added Python 3.11 to test matrix (#107)
* on certain Linux distribution the mpdecimal library is missing, which causes runtime errors. This is now detected and reported to the users (#108)
* added -n CLI option to allow negative balances on exchanges (#106)
* multiple small documentation improvements

## 1.5.0
* added support for Spain (see #97)

## 1.4.2
* fixed small bug in rp2_full_report generator: OUT transactions had slightly incorrect fiat_out field. The displayed value was fiat_out_no_fee - fiat fee, instead of fiat_out_no_fee. This bug didn't affect actual tax computation or the tax_report output: it only affected the fiat_out field in the OUT table of rp2_full_report.

## 1.4.1
* added new RP2RuntimeError to handle non-recoverable problems without using Exception

## 1.4.0
* added support for Japan
* temporarily disable LIFO and HIFO (see https://github.com/eprbell/rp2/issues/79)
* documentation improvements

## 1.3.1
* fixed #77: accounting engine AVLTree keys didn't normalize timezones, which caused a rare but obscure bug in certain cases
* added debug log for progress of tax engine during lot accounting. This should make it much easier to debug certain user data errors, such as "Total in-transaction crypto value < total taxable crypto value"
* fixed tax_report_us plugin bug: investment expenses sheet was resized only with number of move transactions (ignoring number of fee ones): this caused a row overflow when generating tax_report_us output under certain conditions
* minor documentation improvements

## 1.3.0
* configuration files are no longer expressed in JSON format: they now use the INI format. Old JSON-format configuration files can be converted automatically to the new INI format with the following command: rp2_config <json_config>

## 1.2.0
* added support for [switching accounting methods year over year](https://github.com/eprbell/rp2/tree/main/docs/user_faq.md#can-i-change-accounting-method)
* added support for simplified accounting method plugin creation. With this new infrastructure a new accounting method can be added by defining just two small methods. See [documentation](https://github.com/eprbell/rp2/blob/main/README.dev.md#adding-a-new-accounting-method)
* updated documentation with new accounting method features

## 1.1.0
* fixed 2 bugs in HIFO plugin: see #74 for details. If you're using HIFO, be sure to upgrade to this or later version.
* refactored classic computer science data structures in separate Prezzemolo library
* added FAQs and tweaked documentation

## 1.0.9
* revised and improved all documentation
* added FAQs
* minor fixes

## 1.0.8
* added generated report localization infrastructure: it's now possible to generate taxes for any country in any language (e.g. Japanese taxes in French). See README.dev.md for details
* added -g command line option to select the language to use for generated reports
* default generators are now specified in the country plugin (so that each country can select their allowed generators)
* allowed accounting methods are now specified in the country plugin (so that each country can select their allowed accounting methods)
* minor fixes in the Legend generation code
* updated documentation with new Localization section and updated Country and Report plugin sections with latest API changes
* added user FAQs

## 1.0.6
* added HIFO accounting method plugin
* updated documentation and FAQs

## 1.0.5
* added country plugin for Japan
* small improvements in documentation

## 1.0.4
* fixed issue #39: if ODS file had numeric unique_id it tripped the type checking system
* added support for generators section in configuration: this allows users to select which generator plugins to run. Also deprecated -l/--plugin CLI options
* updated documentation with new generators section description
* added FAQ

## 1.0.3
* minor improvements

## 1.0.2
* new open positions plugin, showing a variety of information on unrealized gains and losses (https://github.com/eprbell/rp2/pull/35)
* minor improvements to documentation

## 1.0.0
* Tax season is over: time for RP2 to hit v1.0.0! RP2 (and DaLI) gained a lot of users and traction in less than one year of existence (https://star-history.com/#eprbell/rp2&Date). During this time lots of bugs were fixed and features added. Thanks to everybody who engaged with PRs, issues, discussions and DMs.

## 0.9.31
* fixed a bug in rp2_full_report generator reported in #31: in out-transactions if crypto_fee == 0 and fiat_fee > 0, the fiat fee was reported as zero (but this affected only the output, not the tax calculation which was correct)
* added some user FAQs

## 0.9.30
* minor improvements to documentation

## 0.9.29
* various improvements to documentation

## 0.9.28
* RP2 logo worked on Github, but not on Pypi: fixed

## 0.9.27
* added RP2 logo to readme.md
* improved an error message when disposed-of crypto is greater than acquired crypto

## 0.9.26
* removed requirements.txt: now using dev section in setup.cfg, which avoids duplication of information
* added FAQ on Excel being unable to open some RP2-generated ODS files

## v0.9.25
* added initial version of developer FAQ document: https://github.com/eprbell/rp2/blob/main/docs/developer_faq.md
* minor refactoring edits

## v0.9.24
* added crypto_fee to InTransactions (by popular demand): previously in-transaction fee would only accept fees in fiat, but in certain situations fee is paid in crypto (e.g. crypto conversion, etc.). With this fix, either crypto_fee or fiat fee can be assigned (not both). If fiat_fee is assigned, crypto_fee is set to 0. If crypto_fee is assigned, fiat_fee is set to crypto_fee * spot_price. The reason for this behavior is that if the fee is paid in fiat, then no crypto is used for the fee, but if the fee is paid in crypto, then its converted fiat value is needed to compute taxes. Note that RP2 models a non-zero crypto_fee with a separate fee-typed out-transaction.
* added new unit test for the new InTransaction crypto_fee (input/test_data4.ods)
* updated documentation to reflect new features from this release
* added a new FAQ on crypto rewards and reworded various answers.

## v0.9.23
* added fee-only transactions: this type of transactions occur in certain DeFi scenarios (see [relevant FAQ](https://github.com/eprbell/rp2/tree/main/docs/user_faq.md#how-to-handle-fee-only-defi-transactions) for more)
* added documentation of transparent computation, including one new FAQ on how to verify RP2 tax computation results: https://github.com/eprbell/rp2/blob/main/docs/user_faq.md#how-to-verify-that-tax-computation-is-correct
* minor edits to documentation

## v0.9.19
* added new FAQs
* added pointers in documentation to DaLI, the data loader and input generator for RP2: https://github.com/eprbell/dali-rp2

## v0.9.18
* improved error message when ods_parser._process_constructor_argument_pack tries to parse a numeric argument and fails because the value is not numeric

## v0.9.17
* added an extra check in IntraTransaction constructor: if spot_price == 0 and fee > 0 then raise an error (because the fiat value of the fee cannot be computed)
* minor edits to documentation

## v0.9.16
* in the tax_report_us output the following tabs had the description field mistakenly hidden: Airdrops, Income, Interest, Mining, Staking, Wages. All other tabs didn't have the problem. The hidden field is now visible
* the unique_id field (containing hash or exchange-specific id) is now generated in the output files (both tax_report_us and rp2_full_report)

## v0.9.15
* added Income sheet to plugin ODS template (needed by tax_report_us generator to support the new Income InTransaction type)

## v0.9.14
* added support for Income-type InTransaction (to capture misc income like Coinbase Earn)
* renamed old unique_id field to internal_id and added a new unique_id field to all transactions, which captures hash for IntraTransactions and exchange-specific unique ids for In/OutTransactions
* updated documentation to reflect latest changes
* minor fixes and refactoring

## v0.9.13
* Add py.typed to rp2 package to indicate type hint support.

## v0.9.12
* Added support for multiple logger names (e.g. plugins can use different logger names than core RP2 code).

## v0.9.11
* refactored to_string() method to be top-level, so that it's easier to use in external projects.
* added [RP2 Ecosystem](https://github.com/eprbell/rp2/tree/main/README.md#rp2-ecosystem) paragraph to README.md
* added a few more FAQs to user frequently asked questions document
* improved CLI description
* minor fixes

## v0.9.10
* fixed [issue #6](https://github.com/eprbell/rp2/issues/6): OUT transaction fee is now a deduction as per https://www.irs.gov/publications/p544 and https://www.taxbit.com/blogs/cryptocurrency-tax-guide (previously it was considered part of proceeds and therefore taxed)
* restructured User FAQ document
* added several questions to User FAQ document (many of them DeFi-related)
* various edits and improvements throughout entire documentation

## v0.9.9
* add DONATE and GIFT-typed InTransactions
* changed Legend sheet to include time filter information
* updated documentation to reflect changes in this version

## v0.9.8
* added hyperlinks to rp2_full_report output:
  * taxable events and acquired lots in tax sheet are now hyperlinked to their definition line in the in-out sheet. In LibreOffice, CTRL-click on them to jump to the target (on Mac Command-click)
  * summary lines in the Summary sheet are now hyperlinked to the first line of the given year in the tax sheet
* modified time filter CLI options (-f and -t) to accept a full date (YYYY-MM-DD): so it's now possible to filter transactions before and after a given day
* major refactoring: renamed "from lot" and "in lot" to "acquired lot" throughout identifiers, strings, templates, documentation, etc.
* updated documentation to reflect changes in this version

## v0.9.7
* added profiler instrumentation
* added large input test and refactored ODS output test
* removed rmtree("output") from test_ods_output_diff.py: it modifies the file system, which can cause problems when running tests in parallel (currently not enabled, but that may change in the future).
* minor fixes

## v0.9.6
* fixed a bug in timestamp check: in and out lots were not allowed to have the same timestamp, but in certain scenarios it could happen (e.g. high-frequency trading)
* fixed a subtle corner-case bug in LIFO, which caused the first gain/loss pair to be incorrect: the minimal input that reproduced the bug is now captured in one of the tests (test_data2.ods, sheet B1). This ensures there will not be a regression.
* disable a link check in user faq: the link was failing the check (incorrectly) on Github actions

## v0.9.5
* added new LIFO tests
* minor fixes

## v0.9.4
* added accounting-method programmable plugin infrastructure: by subclassing AbstractAccountingMethod it's now possible to add support for a new accounting method (previously only FIFO was hard-coded in)
* added accounting-method plugins: FIFO, LIFO
* added accounting-method-specific tests, plus additional tests of internal classes (both new and old)
* Added Legend sheet to tax_report_us output
* updated documentation to reflect changes in this version
* minor fixes

## v0.9.3
* added country-specific programmable plugin infrastructure: by subclassing AbstractCountry it's now possible to add support for a new country (currently only US is supported)
* abstracted out currency from APIs and code in general: references to "usd" have been changed to "fiat"
* updated documentation to reflect changes in this version

## v0.9.2
* Verified software is up to date for FY 2021
* Wrote several answers in User FAQ document
* Minor fixes

## v0.8.1
* Added several new tests (from/to_year command line option variations and new transaction types)
* Reworked time filter logic to fix two bugs related to -f and -t options:
  * with time filtering on, running sums reflected only filtered transactions, instead of all transactions (in other words, running sums should not be affected by filtering)
  * with time filtering on, number of fractions reflected also fractions with year higher than time filter
  * with time filtering on, sold lot percentages would be shown incorrectly in some cases
* Updated documentation: various fixes and improvements

## v0.8.0
* added new transaction types: AIRDROP, HARDFORK, INTEREST, MINING, STAKING, WAGES. Removed transaction type EARN, which used to encompass all the above types
* revisited output generators: rp2_report was renamed to rp2_full_report and mock_8949_us was renamed to tax_report_us. The tax_report_us plugin now generates one sheet per taxable event type: Airdrops, Capital Gains, Donations, Gifts, Hard Forks, Interest, Investment Expense, Mining, Staking, Wages.
* fixed bug in from/to_year logic: entry sets didn't consider the time filter in certain corner cases
* updated documentation to reflect above changes

## v0.7.3
* Added from/to_year command line option

## v0.7.2
* Minor fixes related to Pypi package distribution and upload

## v0.7.1
* Minor fixes related to Pypi package distribution and upload

## v0.7.0
* First version uploaded to Pypi
* Added pre-commit hooks
* Added bandit security checks
* Major revision of user and developer documentation
* Fixed lint errors
* Various bug fixes and improvements

## v0.6.0
* First version tracked in change log
* Added Python packaging support
* Switched to high-precision math (decimal.Decimal)
* Finished documentation (except FAQs)
* Added bumpversion
* Various bug fixes and improvements
