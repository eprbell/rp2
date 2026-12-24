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

# Output Files

## Table of Contents
* **[Introduction](#introduction)**
* **[Reports Valid for Any Country](#reports-valid-for-any-country)**
  * **[RP2 Full Output Report: Transparent Computation](#rp2-full-report-transparent-computation)**
    * [Hyperlinks](#hyperlinks)
  * **[Open Positions Report: Unrealized Gains](#open-positions-report-unrealized-gains)**
  * **[Opening Allocation Report: Unused Basis at the Switch](#opening-allocation-report-unused-basis-at-the-switch)**
* **[Country-specific Reports](#country-specific-reports)**
  * **[Tax Report US: Advisor-Friendly Report](#tax-report-us-advisor-friendly-report)**
  * **[Tax Report IE: Advisor-Friendly Report](#tax-report-ie-advisor-friendly-report)**
  * **[Tax Report JP: NTA-Friendly Report](#tax-report-jp-nta-friendly-report)**

## Introduction
RP2 generates output files by running the report plugins, which vary [country by country](https://github.com/eprbell/rp2/blob/main/docs/supported_countries.md).

After running RP2, the output files can be found in the `output` directory or in the directory specified with the -o command line option, with the prefix given with -p at the start of their names (-p is a prefix of the file names: it can't contain `/` or `\`). A description of the various report generators follows below.

RP2 writes the reports of a run in a temporary directory inside the output directory, named `.rp2_new_reports_` followed by random characters, and moves them into the output directory only when all of them are written. If a report can't be written, the output directory stays as it was: no report is lost or half-written. A run writes the reports of the generators that it runs: the default ones of the country, or those of the `generators` field of the [config file](input_files.md#the-config-file). Each of them replaces the report with the same name written by an earlier run, except the [opening allocation report](#opening-allocation-report-unused-basis-at-the-switch), which is kept, and the reports of the other generators stay as they were. So don't keep data that you enter in a report (e.g. the prices in the [Open Positions report](#open-positions-report-unrealized-gains)) only in that report: the next run that writes it replaces it. So a run that selects some generators leaves the reports of earlier runs for the others: e.g. after a run of all the reports, a run with `generators = open_positions` replaces only the Open Positions report, and the full report, the tax report and the opening allocation report of the earlier run stay as they were. Runs that use the same output directory move their reports into it one at a time: while a run moves its reports, another run waits (for at most a minute: then it stops with an error and moves nothing), so a kept report is never overwritten. For this, RP2 keeps an empty file named `.rp2_publish.lock` in the output directory. If a run can't lock this file (e.g. on some network drives), it warns and doesn't wait. The log lists the reports of the run (the `Output file:` lines).

If a run stops before its reports are in place, what is left depends on how it stops:
* a report can't be written (e.g. the disk is full): RP2 deletes the temporary directory, and the output directory is as it was (the log says "No report was written");
* a report can't be moved into the output directory (e.g. on Windows, a report of the earlier run that is open in a spreadsheet program can't be replaced): RP2 moves back the files it had already moved, and the output directory is as it was. If it can't move a file back, the log names the file and where it belongs ("Couldn't move ... back to ..."): move it back yourself. RP2 then keeps the temporary directory, which can contain such files: delete it only after that;
* the run ends abruptly (e.g. it's killed, or the computer is turned off): nothing is undone, and its temporary directory stays in the output directory. Look in it for a directory whose name starts with `.replaced_`:
  * if it contains files, they are reports of the earlier run that the interrupted run had already replaced, and they may be their only copy (e.g. an Open Positions report in which you entered prices), while the output directory can contain reports of both runs. Move out the reports that you want to keep, run RP2 again, so that the output directory has the reports of one run, and then delete the temporary directory. An opening allocation report that the interrupted run renamed stays in the output directory with its new name;
  * if there is none, or it's empty, the temporary directory contains only reports of the interrupted run: it can be deleted.

After a power loss, the file system may not have saved the last moves of a run, also of a run that ended: check the output directory and the temporary directories as above.

## Reports Valid for Any Country

The following reports are valid for any country.

### RP2 Full Report: Transparent Computation
The rp2_full_report.ods output file is a comprehensive, ODS-format report containing full details about the computed taxes (which can be useful in case of audit): complete transaction history with hyperlinks, long/short capital gains, cost bases, balances, average price, in/out lot relationships and fractioning. See [crypto_example_fifo_rp2_full_report.ods](../input/golden/us/crypto_example_fifo_rp2_full_report.ods) (an example of this output for input file [crypto_example.ods](../input/crypto_example.ods)) and screenshots further down in this document.

This report makes it possible to follow step-by-step the process RP2 uses to produce results and verify them. It contains:
* a Legend sheet containing accounting method information and the meaning of each column and keyword
* a Summary sheet containing total short/long term capital gains per year, per cryptocurrency. Here follows an example of this sheet: ![RP2 full report summary example](images/rp2_full_report_output_summary.png)
* two sheets per cryptocurrency, named after it. ezodf, which writes the reports, replaces quotes, tabs and carriage returns with spaces in sheet names, and LibreOffice compares sheet names ignoring case: if two cryptocurrencies of the report would have sheets with the same name, the one that comes later in sorted order (by character code) has a number in the names of its sheets, e.g. with `B 1` and `B'1` the sheets of `B 1` are *B 1 In-Out* and *B 1 Tax*, and those of `B'1` *B 1 (2) In-Out* and *B 1 (2) Tax*:
  * *cryptocurrency* In-Out: full transaction history for the given *cryptocurrency*, organized by direction (In, Out, Intra). Taxable events are shown in blue, with taxable amount in yellow. The *In* table has a *Sent/Sold* column showing which lots have been fully or partially sold (in purple). Timestamps are homogenized (in the user input spreadsheet they may have different formats), transactions are sorted by time and some running sums are computed. Here follows an example of this sheet: ![RP2 full report in-out example](images/rp2_full_report_output_in_out.png)
  * *cryptocurrency* Tax: full tax computation details for the given *cryptocurrency*: long/short capital gains, cost bases, balances, average price, in/out lot relationships and fractions. In this sheet, blue refers to taxable events and outgoing (sold, donated, etc.) transactions, purple refers to cost basis and incoming (purchased, received) transactions and yellow refers to taxable amount. The Intra-Flow Detail table shows the mapping between taxable event fractions and in-transaction fractions. Here follows an example of this sheet: ![RP2 full report tax example](images/rp2_full_report_output_tax.png)

#### Hyperlinks
The RP2 Full Report contains hyperlinks to facilitate navigation: in LibreOffice, CTRL-click (on Mac, Command-click) on a cell to jump to the target. The following content is hyperlinked:
  * taxable events and acquired lots in *cryptocurrency* Tax sheet are hyperlinked to their definition line in the *cryptocurrency* In-Out sheet. With per-wallet application, coins that came to a wallet through transfers or the opening allocation are in a lot that RP2 creates for that wallet, which has no line: the Tax sheet shows the unique id of their original lot (the input transaction they come from) and links to its line, and the lot's description adds the wallet and RP2's lot, e.g. `1/1: 1.00000000 of 2.00000000 BTC in Kraken/Bob (lot t1/-1)`. The Acquired Lot Fraction % is the fraction of the original lot, as for any other lot: e.g. 20% when the sale takes 1 coin of a lot of 2 coins that came from a purchase of 5 coins (the description says `1 of 2`). RP2's lot is named after the transfer (`t1`), or after the original lot for the opening allocation, plus a negative number that RP2 assigns in the order in which it creates lots and transactions of its own, for all assets: the number is the same in all the reports of a run, but it can change when the input changes. If the transfer or the original lot has no unique id, RP2's lot is named after its row in the input instead, e.g. `(lot -1 of the transfer in row 11 of the B1 input sheet)` or `(lot -5 of the lot in row 3 of the B1 input sheet)`. If a date filter (`-f`, `-t`) leaves the line out of the In-Out sheet, the cells have no link. A taxable event or a lot without unique id is named by its row in the input file in its Unique Id cell, with or without date filters, e.g. `row 4 of the B1 input sheet`, and the crypto fee of a purchase without unique id, which RP2 models as an out-transaction of its own, is named after the purchase, e.g. `crypto fee of row 4 of the B1 input sheet`;
  * summary lines in the Summary sheet are now hyperlinked to the first line of the given year in the *cryptocurrency* Tax sheet. The Summary has whole years, from the year of the `-f` date, while the Tax sheet starts at the `-f` date: if a year has no line in the Tax sheet (e.g. with `-f 2024-06-01` and sales only in March 2024), its summary line has no link.

### Open Positions Report: Unrealized Gains
The open_positions_\*.ods output file is an ODS-format spreadsheet designed to provide information on assets with non-zero crypto balances including gains and losses.

The report contains:
* a Legend sheet containing the accounting method and the meaning of each column and keyword
* the Input sheet for entering current asset values (or asset values on a given date to be used for the calculations per user requirements). Each run that writes this report replaces the earlier one with a new one, whose Input sheet has no prices: the prices you entered in the earlier report are lost. To keep them, save a copy of the report with another name before you run RP2 again (RP2 leaves files with other names as they are), or keep the prices elsewhere. ![Open Positions input tab example](images/open_positions_input.png)
* the Asset sheet which among other things shows the crypto balance, cost basis information (by unit and in whole) and portfolio weighting of each asset as well as the unrealized / market value and the gains / loss data in fiat and percentage terms in addition to further breakdowns. This tab summarizes the information by asset and holder. ![Open Positions asset tab example](images/open_positions_asset.png)
* The Asset - Exchange sheet provides the same information as the asset tab, but further breaks the information down by exchange. ![Open Positions asset exchange tab example](images/open_positions_asset_exchange.png)

The cost basis of each exchange depends on how the asset is computed at the end of the report period (see [universal and per-wallet application](user_faq.md#do-accounting-methods-use-universal-or-per-wallet-application)):
* universal application: the asset's remaining cost basis is shared among its exchanges in proportion to their balances, so all exchanges have the same per-unit cost basis. Current limitation (also in RP2 1.7.2): with a from date (`-f`), the remaining cost basis comes only from the lots acquired from that date, but the balances include every unit held at the to date, so the cost basis, the per-unit cost basis and the unrealized gains are wrong if units bought before the from date are still held. E.g. 1 unit bought for 100 on exchange A on 2024-03-01 and 1 unit bought for 1,000 on exchange B on 2024-09-01: with `-f 2024-06-01 -t 2024-12-31` each exchange shows 500 instead of 550, and the holder 1,000 instead of 1,100. For the right cost basis, generate the report without `-f` and with the same `-t`: the report shows the holdings at the to date in any case;
* per-wallet application (for assets that need it in the report period, see the [FAQ](user_faq.md#how-do-i-use-per-wallet-application)): each exchange shows the actual cost basis of the units it holds at the end of the report period (the to date), whatever the from date, and the Asset sheet adds up the exchanges of each holder. Example: 1 unit bought for 100 on exchange A and 1 unit bought for 1,000 on exchange B: A shows 100 and B 1,000 (universal application would show 550 for each).

### Opening Allocation Report: Unused Basis at the Switch
The opening_allocation.ods output file is generated for countries that switch from universal to per-wallet application (the US, on January 1st, 2025: see the [FAQ](user_faq.md#how-do-i-use-per-wallet-application)), if the report reaches the switch (whatever the `-f` date: the allocation is the starting point of every later year) and some wallet holds units then. It shows how the cost basis of those units was assigned to the wallets with the allocation rule of the config file (for the US rules see [USA](supported_countries.md#per-wallet-application-from-2025)), as it was made at the switch: transactions after the switch don't change it. If a run has no opening allocation (e.g. the report ends before 2025), the file isn't generated. If the config file has a `generators` field, add `opening_allocation` to it to get this report.

The report contains a Legend sheet (accounting method and the meaning of each column) and these sheets, with a block of rows for each asset:
* Summary: the switch instant and time zone (the `timezone` of the config file), the rule (allocation method, wallet order and the config fields they come from, e.g. `unused_basis_allocation_wallet_order.BTC` for a per-asset override; "Automatic" if only one wallet holds units, which needs no rule) and the totals that must match: the units of the unused lots, of the allocated pieces and of the wallets at the switch, and the cost basis of the unused lots and of the allocated pieces (RP2 stops with an error if they don't match);
* Wallets: the units each wallet held at the switch (its opening balance, computed from the transactions before it) and the units, cost basis and number of pieces it received. Wallets in the order that held nothing receive nothing;
* Unused Lots: the lots that universal application hadn't disposed of at the switch, in the order of the allocation method: unique_id and row in the input, acquisition date, wallet where they were acquired, spot price, units, unused units, per-unit cost basis and unused cost basis;
* Allocation: one row for each piece of an unused lot assigned to a wallet: the wallet, the source lot (unique_id, input row and acquisition date), units, per-unit cost basis and cost basis.

Example: in 2024 buy 10 coins for $100 each on Coinbase (lot i1) and 10 for $200 each on Kraken (lot i2), then move 5 coins from Coinbase to Kraken. At the switch Coinbase holds 5 coins and Kraken 15. With FIFO and the wallet order Kraken, Coinbase, the Allocation sheet has three rows: Kraken gets 10 coins of i1 ($1,000) and 5 coins of i2 ($1,000), and Coinbase the other 5 coins of i2 ($1,000).

The report can be part of the records of the allocation (for the US see [USA](supported_countries.md#per-wallet-application-from-2025)), so RP2 never deletes or overwrites it. When a run of the opening allocation generator (one of the default generators in the US) finds in the output directory an opening allocation report with the name of its own (the same `-p` prefix and accounting method, or `mixed` if the method changes over the years), it renames it with the time the file was last written: e.g. `crypto_example_fifo_opening_allocation.ods`, written on December 8th, 2026 at 01:02:03, becomes `crypto_example_fifo_opening_allocation_2026-12-08_010203.ods` (with `_1`, `_2`, ... added if that name is taken). It does so whether the run writes this report or not (e.g. a run whose report ends before the switch writes none), so that the output directory doesn't mix it with the reports of the run, and the log names both files. Opening allocation reports with another prefix or method are left as they are, and so are all of them in a run without this generator (e.g. with `generators = open_positions`).

The report shows the allocation that RP2 computes from the input and the config file. It doesn't by itself prove that the allocation was made in time, or that its rule meets the requirements of the country (for the US see [USA](supported_countries.md#per-wallet-application-from-2025)). Keep with it the input and the config file it was computed from: they are needed to compute it again, and when lots tie on the sort key of the allocation method, their rows in the input decide which goes first (see [Accounting Methods](supported_countries.md#accounting-methods)).

## Country-specific Reports

The following reports are country-specific.

### Tax Report US: Advisor-Friendly Report
This is a US-specific tax-advisor-friendly report that can be understood by tax professionals (not necessarily specializing in crypto). It can be used to fill form 8949, etc: see [crypto_example_fifo_tax_report_us.ods](../input/golden/us/crypto_example_fifo_tax_report_us.ods) (an example of this output for input file [crypto_example.ods](../input/crypto_example.ods)) and screenshots further down.

The tax_report_us.ods output file contains a legend sheet and a sheet per taxable event type (if there are no taxable events for a given event type, its respective sheet is not generated):
* Airdrops;
* Capital Gains (triggered by cryptocurrency sales);
* Donations (cryptocurrency given to a qualified charity);
* Gifts (cryptocurrency gifted to a friends or family);
* Hard Forks;
* Income;
* Interest;
* Investment Expenses (cryptocurrency fee paid when moving funds between two accounts owned by the same person, and other fees paid in cryptocurrency, e.g. to effect an exchange: for an exchange whose transactions are linked in the input, from 2025 their value is also a cost that reduces the proceeds of its sale in Capital Gains, see [Exchanges from 2025](supported_countries.md#exchanges-from-2025));
* Mining;
* Staking;
* Wages.

These sheets are in the format of form 8949 and are meant for tax preparers, who can use it to fill the appropriate forms. Every line corresponds to a taxable event and describes it. The left part (with white header) mimics form 8949: cost basis, capital gains, proceeds, etc. The right part (with gray header) contains additional information that can be used to identify the transactions in the user's records or in the [rp2_full_report output](#rp2-full-report-transparent-computation): full timestamp of date sold, capital gains type (long or short), lot fraction information, transaction type, unique_id, etc. The unique_id of a lot is the one of its original lot, as in the [rp2_full_report output](#hyperlinks). A transaction without unique_id is named by its row in the input file instead (e.g. `row 4 of the B1 input sheet`), as in the rp2_full_report output. In this sheet blue refers to taxable events and purple to in-transactions (purchased, earned, etc.).

Each sheet has a [specific tax treatment](https://github.com/eprbell/rp2/blob/main/docs/user_faq.md#which-crypto-tax-forms-to-file).

Here follows an example of the Capital Gains sheet:

![tax report us output capital gains](images/tax_report_us_output_capital_gains.png)

And an example of the Interest sheet:

![tax report us output interest](images/tax_report_us_output_interest.png)

### Tax Report IE: Advisor-Friendly Report
This is a Ireland-specific tax-advisor-friendly report that can be understood by tax professionals (not necessarily specializing in crypto). It follows the same format as the [US variant](#tax-report-us-advisor-friendly-report).

### Tax Report JP: NTA-friendly Report
This is a Japan-specific report: tax_report_jp.ods output file contains a legend sheet, a summary sheet for every year, and a calculation sheet per asset and year, named after the asset and the year (e.g. *B1_2024*). Assets of the report that would have sheets with the same name have a number, as in the [full report](#rp2-full-report-transparent-computation): e.g. *B 1_2024* for `B 1` and *B 1 (2)_2024* for `B'1`.

The NTA (National Tax Agency) provides an excel spreadsheet for calculating the total average of each crypto asset per year. This report generates a similar report and can be optionally submitted with an individual's taxes or provided to the NTA if requested.

The summary sheet contains the total for the tax year. This is what is normally reported as "miscellaneous income" (雑所得). However, it may be reported as business income in certain circumstances. Please do your own research.
