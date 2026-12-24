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

# Input Files: ODS Spreadsheet and Config File

## Table of Contents
* **[Introduction](#introduction)**
* **[The Input Spreadsheet](#the-input-spreadsheet)**
  * [IN-Transaction Table Format](#in-transaction-table-format)
  * [OUT-Transaction Table Format](#out-transaction-table-format)
  * [INTRA-Transaction Table Format](#intra-transaction-table-format)
  * [Amounts](#amounts)
  * [Timestamps](#timestamps)
* **[The Config File](#the-config-file)**

## Introduction
RP2 requires two files as input:
* an [ODS-format spreadsheet](#the-input-spreadsheet), containing crypto transactions (ODS-format files can be opened and edited with [LibreOffice](https://www.libreoffice.org/) and many other spreadsheet applications), originally reported in the user's records of exchange and wallet activity. The [crypto_example.ods](../input/crypto_example.ods) provides an example of an .ods input file;
* a [config file](#the-config-file), describing the format of the spreadsheet file: what value each column corresponds to (e.g. timestamp, amount, exchange, fee, etc.) and which cryptocurrencies, exchanges and account owners to expect. If desired, the [crypto_example.ini](../config/crypto_example.ini) file  can be used as an config example or boilerplate.

The two input files can either:
* be generated automatically using [DaLI](https://github.com/eprbell/dali-rp2), the data loader and input generator for RP2, or
* be prepared manually by the user.

## The Input Spreadsheet
The input spreadsheet is in .ods format and contains one or more sheets. Each sheet is named after one cryptocurrency and contains all transactions denominated in it (allowed cryptocurrencies are defined in the **assets** section of the config file). Each sheet is composed of the following tables:
* The **IN**-table (mandatory) contains transactions describing crypto flowing in (e.g. airdrop, buy, hard fork, income, interest, mining, staking, wages):
  * the first row contains the **IN** keyword in column A
  * the second row is the table header: the meaning of each header cell is defined in the **in_header** section of the config file
  * the following rows describe one **IN**-transaction each
  * the last row contains the **TABLE END** keyword in column A
* The **OUT**-table (optional) contains transactions describing crypto flowing out (e.g. donate, fee, gift, lost, sell, staking):
  * the first row contains the **OUT** keyword in column A
  * the second row is the table header: the meaning of each header cell is defined in the **out_header** section of the config file
  * the following rows describe one **OUT**-transaction each
  * the last row contains the **TABLE END** keyword in column A
* The **INTRA**-table (optional) contains transactions describing crypto moving across accounts owned by the same person (or multiple people filing taxes jointly):
  * the first row contains the **INTRA** keyword in column A
  * the second row is the table header: the meaning of each header cell is defined in the **intra_header** section of the config file
  * the following rows describe one **INTRA**-transaction each
  * the last row contains the **TABLE END** keyword in column A

The header row holds the names of the columns: if the row after a table keyword has numbers in its amount or price columns (e.g. `crypto_in` or `spot_price`), it's a transaction, so the table has no header row, and RP2 stops with an error that names the row.

Here follows an example of an input spreadsheet with 2 sheets (one for BTC and one for ETH) and 3 tables (IN, OUT and INTRA). Note that in this case the user decided to have some custom columns for their own purposes: these columns must not be referenced in the config file and will be ignored by RP2. See also an [ODS spreadsheet example](../input/crypto_example.ods) to learn more.
![Input spreadsheet example](images/input_spreadsheet.png)

### **IN**-Transaction Table Format
**IN**-transactions describe crypto flowing in (e.g. airdrop, buy, hard fork, income, interest, mining, staking, wages) and are contained in the **IN**-table. They have the following parameters (parameter/column mapping is described in the **in_header** section of the config file):
  * **timestamp**: time at which the transaction occurred. It must have a date with year (four digits), month and day, a time, and a time zone at the end, right after the time. E.g.: "2020-01-21 11:15:00+00:00". See [timestamps](#timestamps) for the accepted formats.
  * **asset**: which cryptocurrency was transacted (e.g. BTC, ETH, etc.). It must match the name of the spreadsheet and one of the values in the **assets** section of the config file.
  * **exchange**: exchange or wallet on which the transaction occurred (e.g. Coinbase, Coinbase Pro, BlockFi, etc.). It must match one of the values in the **exchanges** section of the config file.
  * **holder**: exchange account or wallet owner. It must match one of the values in the **holders** section of the config file.
  * **transaction_type**: AIRDROP, BUY, DONATE, GIFT, HARDFORK, INCOME, INTEREST, MINING, STAKING or WAGES.
  * **spot_price**: value of 1 unit of the given cryptocurrency at the time the transaction occurred.
  * **crypto_in**: how much of the given cryptocurrency was acquired with the transaction (without fee). It must be positive, also for STAKING: record a staking loss as an out-transaction of type STAKING (see [How to Handle Losses from Staking?](user_faq.md#how-to-handle-losses-from-staking)).
  * **crypto_fee**: (optional) crypto value of the transaction fees. This field is mutually exclusive with fiat_fee. If fiat_fee is assigned, crypto_fee is set to 0. If crypto_fee is assigned, fiat_fee is set to crypto_fee * spot_price. The reason for this behavior is that if the fee is paid in fiat, then no crypto is used for the fee, but if the fee is paid in crypto, then its converted fiat value is needed to compute taxes. Note that RP2 models a non-zero crypto_fee with a separate fee-typed out-transaction.
  * **fiat_in_no_fee** (optional): fiat value of the transaction without fees. If not provided, RP2 will compute this value automatically.
  * **fiat_in_with_fee** (optional): fiat value of the transaction with fees. If not provided, RP2 will compute this value automatically (fiat_in_no_fee + fiat_fee). This is the cost basis of the crypto acquired: if it's provided, RP2 uses it as it is (with a warning if it's not fiat_in_no_fee + fiat_fee), also with [per-wallet application](user_faq.md#how-do-i-use-per-wallet-application), where the units that a transfer or the allocation at the switch moves to a wallet keep their share of it: e.g. 0.4 units of a purchase of 1 unit with a fiat_in_with_fee of $101 cost $40.40.
  * **fiat_fee**: (optional) fiat value of the transaction fees. This field is mutually exclusive with crypto_fee. If fiat_fee is assigned, crypto_fee is set to 0. If crypto_fee is assigned, fiat_fee is set to crypto_fee * spot_price. The reason for this behavior is that if the fee is paid in fiat, then no crypto is used for the fee, but if the fee is paid in crypto, then its converted fiat value is needed to compute taxes.
  * **unique_id** (optional): hash or exchange-specific unique identifier for the transaction.
  * **notes** (optional): user-provided description of the transaction.
  * **exchange_out_asset** and **exchange_out_unique_id** (optional, both or neither): for a BUY that is the purchase side of a crypto-to-crypto exchange, the link to its sale: the asset given and the `unique_id` of its SELL out-transaction, in the sheet of that asset (e.g. `ETH` and `x7`). The two rows must have the same timestamp, exchange and holder, and a sale can have one purchase: RP2 checks the links and stops with an error that names the rows. With these columns, RP2 reads the sheets of all the assets, also with `-a`. What a link changes depends on the country: see [How to Link the Two Sides of an Exchange?](user_faq.md#how-to-link-the-two-sides-of-an-exchange).
  * **withholding** (optional): for a linked BUY whose broker withheld part of the units received, why it withheld its `crypto_fee` units: `service_fee` (to pay for its services) or `backup_withholding`. `crypto_in` is then the units received before the withholding, and `crypto_fee` must be fewer. Blank means no withholding: a `crypto_fee` is then a fee paid with units held before.

### **OUT**-Transaction Table Format
**OUT**-transactions describe crypto flowing out (e.g. donate, fee, gift, sell) and are contained in the **OUT**-table. They have the following parameters (parameter/column mapping is described in the **out_header** section of the config file):
  * **timestamp**: time at which the transaction occurred. It must have a date with year (four digits), month and day, a time, and a time zone at the end, right after the time. E.g.: "2020-01-21 11:15:00+00:00". See [timestamps](#timestamps) for the accepted formats.
  * **asset**: which cryptocurrency was transacted (e.g. BTC, ETH, etc.). It must match the name of the spreadsheet and one of the values in the **assets** section of the config file.
  * **exchange**: exchange or wallet on which the transaction occurred (e.g. Coinbase, Coinbase Pro, BlockFi, etc.). It must match one of the values in the **exchanges** section of the config file.
  * **holder**: exchange account or wallet owner. It must match one of the values in the **holders** section of the config file.
  * **transaction_type**: DONATE, FEE, GIFT, LOST (useful to represent lost coins, due to exchange bankruptcy, theft, etc.), SELL or STAKING (useful to represent staking losses, due to node being offline, etc.).
  * **spot_price**: value of 1 unit of the given cryptocurrency at the time the transaction occurred.
  * **crypto_out_no_fee**: how much of the given cryptocurrency was sold or sent with the transaction (excluding fees).
  * **crypto_fee**: crypto value of the transaction fees.
  * **crypto_out_with_fee** (optional): how much of the given cryptocurrency was sold or sent with the transaction (including fees). If not provided, RP2 will compute this value automatically (crypto_out_no_fee + crypto_fee). If provided, RP2 uses it as given for the units that leave the account, in the gain/loss computation and in the balances, with a warning if it's not crypto_out_no_fee + crypto_fee.
  * **fiat_out_no_fee** (optional): fiat value of the transaction without fees. If not provided, RP2 will compute this value automatically.
  * **fiat_fee** (optional): fiat value of the transaction fees. If not provided, RP2 will compute this value automatically. A cash fee of a SELL (`fiat_fee` with `crypto_fee` 0) reduces its amount realized only if the SELL is the sale of a linked exchange and the country allocates the costs of an exchange to its sale (the US from 2025, see [How to Link the Two Sides of an Exchange?](user_faq.md#how-to-link-the-two-sides-of-an-exchange)): otherwise RP2 doesn't use it in the gain computation yet.
  * **unique_id** (optional): hash or exchange-specific unique identifier for the transaction.
  * **notes** (optional): user-provided description of the transaction.
  * **exchange_out_asset** and **exchange_out_unique_id** (optional, both or neither): for a FEE paid in any asset to effect a crypto-to-crypto exchange, the link to its sale, as for an in-transaction (e.g. a fee of 2 USDC paid for the exchange of ETH for BTC). Only a FEE out-transaction can have it, and only if the purchase of the exchange is linked to the same sale.

### **INTRA**-Transaction Table Format
**INTRA**-transactions describe crypto moving across accounts owned by the same person and are contained in the **INTRA**-table. They  have the following parameters (parameter/column mapping is described in the **intra_header** section of the config file):
  * **timestamp**: time at which the transaction occurred. It must have a date with year (four digits), month and day, a time, and a time zone at the end, right after the time. E.g.: "2020-01-21 11:15:00+00:00". See [timestamps](#timestamps) for the accepted formats.
  * **asset**: which cryptocurrency was transacted (e.g. BTC, ETH, etc.). It must match the name of the spreadsheet and one of the values in the **assets** section of the config file.
  * **from_exchange**: exchange or wallet from which the transfer of cryptocurrency occurred (e.g. Coinbase, Coinbase Pro, BlockFi, etc.). It must match one of the values in the **exchanges** section of the config file.
  * **from_holder**: owner of the exchange account or wallet from which the transfer of cryptocurrency occurred. It must match one of the values in the **holders** section of the config file.
  * **to_exchange**: exchange or wallet to which the transfer of cryptocurrency occurred (e.g. Coinbase, Coinbase Pro, BlockFi, etc.). It must match one of the values in the **exchanges** section of the config file.
  * **to_holder**: owner of the exchange account or wallet to which the transfer of cryptocurrency occurred. Typically this is the same value as from_holder (unless multiple people are filing taxes jointly). It must match one of the values in the **holders** section of the config file.
  * **spot_price** (optional): value of 1 unit of the given cryptocurrency at the time the transaction occurred. Sometimes if fee is zero, exchanges don't provide this value.
  * **crypto_sent**: how much of the given cryptocurrency was sent with the transaction. The sending wallet must hold it, also when it sends to itself (the same exchange and holder): e.g. a wallet that holds 1 coin can't send 5 to itself, even if it receives 4.99 back.
  * **crypto_received**: how much of the given cryptocurrency was received with the transaction. The difference between crypto_sent and crypto_received is the transfer fee, which RP2 treats as a disposal (see [If I Transfer Cryptocurrency Between Two Accounts I Own, Is the Fee Taxable?](user_faq.md#if-i-transfer-cryptocurrency-between-two-accounts-i-own-is-the-fee-taxable)). It can be 0, if the whole amount sent went to fees: then the whole amount is the fee and the destination receives nothing. Coins that were lost or stolen rather than paid as a fee are better described by a LOST out-transaction.
  * **unique_id** (optional): hash of the transaction, or in the case of some special off-chain transfers (like from Coinbase to Coinbase Pro) exchange-specific unique identifier for the transaction.
  * **notes** (optional): user-provided description of the transaction.

### Amounts
RP2 reads the numbers of the spreadsheet with 11 decimals: e.g. `0.3580246791372` as 0.35802467914. When the amounts in the spreadsheet empty a wallet, the rounded ones may not add up to zero, so RP2 corrects the rounding of the transfer, sale or fee that empties the wallet: it's empty for RP2 too, and the log names the transaction. E.g. a wallet gets `0.1234567890136` and `0.2345678901236` ETH, which RP2 reads as 0.12345678901 and 0.23456789012: it holds 0.35802467913 ETH. If it then sends everything, `0.3580246791372` ETH, RP2 reads the transfer as 0.35802467913 instead of 0.35802467914, which is more than the wallet holds.

A spreadsheet cell has a limited number of digits too (LibreOffice saves 15), so large amounts have fewer exact decimals: e.g. `12345.678901234567` is saved as 12345.6789012346, and RP2 reads `1234567.123456` as 1234567.12345599988. The correction takes this into account.

Only rounding is corrected: a transfer or sale of more than the wallet holds in the spreadsheet is still an error.

### Timestamps
A timestamp gives the same instant on every computer and on every day. It has:
* a date with year (four digits), month and day, in any format that RP2 reads (e.g. `2020-01-21`, `20200121`, `01/21/2020` or `21 Jan 2020`). ISO 8601 week dates (e.g. `2020-W04-2`) and ordinal dates (e.g. `2020-021`) aren't supported;
* a time with hours and minutes separated by a colon, and optional seconds and fraction of a second (e.g. `11:15`, `11:15:00` or `11:15:00.342`), optionally followed by AM or PM. Right after a `T` that follows the date, the time can also be written in the other forms of ISO 8601: without colons, or with the hours only (e.g. `20200121T111500`, `2020-01-21T1115` or `2020-01-21T11`, which is 11:00). Missing minutes and seconds are 0;
* a time zone at the end, right after the time: a numeric offset (e.g. `+01:00`, `+1:00`, `-0500` or `+05`), or `Z`, `UTC` or `GMT`.

E.g. `2020-01-21 11:15:00+00:00`, `2020-02-01T11:18Z`, `20200201T111800Z` and `01/21/2020 11:15 PM -05:00`. These are rejected, with an error that says what to write instead:
* time zone names and abbreviations, like `CST` or `America/Chicago`: their meaning can depend on the computer (`CST` is US Central time for some and China time for others) or on the date. Older versions of RP2 read an abbreviation that matched the computer's own time zone as that zone, so the same input gave different results on different computers;
* a time zone name with an offset, like `GMT+3`, `UTC-5` or `UTC+00:00`: in common usage `GMT+3` is 3 hours ahead of UTC, but older versions of RP2 read it as 3 hours behind (the POSIX convention). Write the numeric offset only (e.g. `+03:00`);
* more than one time zone (e.g. `10:00:00+01:00 +02:00`), or other text after the time zone (e.g. `10:00:00+01:00 (CET)`);
* a time zone that isn't right after the time, like `Mon Jan 1 10:00:00 UTC 2024` (the output of the Unix `date` command): write the year before the time (e.g. `Mon Jan 1 2024 10:00:00 UTC`);
* a time without a colon, other than right after `T`, like `2024-01-01 1200Z`, `2024-01-01 12 PM +00:00` or `2024-01-01 12h30 +00:00`: a number without a colon can be a year or a time (e.g. `1200` is a year in `5 Mar 1200 10:00`), so write the hours and minutes with a colon (e.g. `12:00`);
* a date without year, month or day (e.g. `Jan 2025 00:00:00Z`), and a two-digit year (e.g. `01/02/24`): older versions of RP2 took the missing part of the date, or the century, from the day they ran.

Older versions of RP2 read most of these. Each accepted timestamp gives the instant that RP2 1.7.2 gave: RP2 rejects some forms that older versions read, but reads none differently.

## The Config File
The config file tells RP2 how to interpret the input spreadsheet (i.e. what values are contained in what column). The purpose of the config file is input flexibility: unfortunately exchanges don't provide user transaction data in a standardized way, so customizing column positions can be useful. See an [example of config file](../config/crypto_example.ini) to learn more.

The config file is in [INI format](https://en.wikipedia.org/wiki/INI_file). In older versions of RP2 the format of the config file was is JSON format (now obsolete): to convert automatically an old JSON config file to INI use the `rp2_config` utility as follows: <pre>rp2_config <em>&lt;json_file&gt;</em></pre>

The config file is structured as described below. Note that:
* optional elements are marked with &#x1F537;;
* the fields of the `in_header`, `out_header` and `intra_header` sections are described in the [input spreadsheet section](#the-input-spreadsheet);
* the `assets` field of the `general` section contains a comma-separated list of all cryptocurrencies the user transacted with;
* the `exchanges` field of the `general` section contains a comma-separated list of exchange or wallet identifiers;
* the `holders` field of the `general` section typically contains only one name, unless multiple people are filing taxes jointly (in which case a comma-separated list is used);
* the `generators` field of the `general` section is optional and contains a comma-separated list of the report generators to run, instead of the default ones of the country: e.g. `generators = open_positions, tax_report_us`. They are described in [output files](output_files.md): `open_positions`, `opening_allocation`, `rp2_full_report` and the tax report of the country, if it has one (e.g. `tax_report_us` for `rp2_us`, also written `us.tax_report_us`). An unknown name is an error that lists the generators available to the country. A run replaces only the reports of the generators that it runs: the reports of the other generators in the output directory stay as they were (see [output files](output_files.md#introduction));
* the `general` section can't contain other fields: e.g. a misspelled field like `generatorz` is an error;
* the `accounting_methods` section is optional and contains information on which accounting methods to use on any given year (see an [example](../config/test_data_multi_method.ini)). Each method is used from its year until the year before the next entry, and every method must be one that the country supports (see [supported countries](supported_countries.md)): e.g. `rp2_es` accepts only `fifo`. Sales and other disposals (e.g. fees) and transfers with a fee need the method of their year, and so does every transfer from the start of per-wallet application (2025 in the US), which moves lots between wallets: the first entry must not come after the first of them. Purchases, income and, before per-wallet application, transfers without a fee can be in earlier years: e.g. with `2021 = fifo`, a transfer without a fee in 2020 and a sale in 2021;
* the country section is optional and contains the choices that depend on the country. Its name is `country.` followed by the country code of the RP2 program you run (e.g. `country.us` for `rp2_us`): a section for another country is an error. Its fields are:
  * `application_mode` (optional): `universal` or `per_wallet`. Each country has a policy of the application modes it allows in each year and RP2 uses its default (in the US: universal application until 2024, per-wallet application from 2025, see [USA](supported_countries.md#usa)). If this field is given, RP2 checks it against every year of the report that needs an application mode (see the [FAQ](user_faq.md#how-do-i-use-per-wallet-application)) and stops with an error if a year doesn't allow it. In the US each year allows only one mode, so this field is never needed;
  * the remaining fields configure per-wallet application, and are rejected for countries that always use universal application (e.g. Japan). They are needed if the report reaches a year that uses per-wallet application (2025 or later in the US) and a coin has transactions in that year or later, or still holds units at the end of the report: RP2 stops with an error if they are missing. The report ends on the `-t` date or, without `-t`, on the date of the last transaction in the report: e.g. a report with `-t 2024-12-31` never needs them (see the [FAQ](user_faq.md#how-do-i-use-per-wallet-application));
  * `timezone` (mandatory if any of the following fields is given): your local time zone, as an [IANA time zone identifier](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones): `UTC` or the Area/Location form, spelled exactly as in the IANA database (e.g. `America/New_York`, not `america/new_york`). Abbreviations like `EST`, `PST` or `CST` are rejected, because their meaning is ambiguous (CST is US Central time to some and China time to others) or depends on the computer's settings, and IANA's `EST` has no daylight saving time. The `Etc/GMT` identifiers are fixed offsets with the POSIX sign, the opposite of common usage: `Etc/GMT+5` is 5 hours behind UTC (UTC-05:00) and `Etc/GMT-5` is 5 hours ahead, all year round. If no `timezone` is given, the date of each transaction is the date of its timestamp, in the time zone of the timestamp, and RP2 says so in the log (`rp2_us` also warns). RP2 reads the time zone data from the system or, where there is none (e.g. on Windows), from the [tzdata](https://github.com/python/tzdata) package, which is installed with RP2. RP2 computes the dates and years of all transactions in this time zone, whatever the time zone of their timestamps: tax years, the accounting method of each year, holding periods, the `-f` and `-t` filters and the dates in the reports (e.g. with `America/New_York`, `2025-12-31T23:30:00-08:00` is on January 1st, 2026). January 1st of the first per-wallet year (the switch) also starts at midnight in this time zone (for the US see [USA](supported_countries.md#per-wallet-application-from-2025)). This can change the results of years before the switch: see the [FAQ](user_faq.md#how-do-i-use-per-wallet-application);
  * `unused_basis_allocation_method` and `unused_basis_allocation_wallet_order`: the rule used to assign the lots that are still unused on January 1st of the first per-wallet year to the wallets that hold funds at that moment. The lots are sorted with the given accounting method (e.g. `fifo`) and the wallets, written as `<exchange>/<holder>` (e.g. `Coinbase/Bob, Kraken/Bob`), are filled in the given order, each up to its balance. These fields are mandatory if more than one wallet holds funds at the switch: if only one wallet holds an asset, all its unused lots go to that wallet. Wallets in the order that hold nothing at the switch get nothing. Lots are split as needed, and each piece keeps the cost basis and acquisition date of its lot. The [opening allocation report](output_files.md#opening-allocation-report-unused-basis-at-the-switch) shows the result. For the US requirements on this rule (e.g. it must be the one recorded in your books and records before January 1st, 2025) see [USA](supported_countries.md#per-wallet-application-from-2025). Either field can be overridden for a single asset by appending `.<asset>` to its name (e.g. `unused_basis_allocation_wallet_order.BTC = Kraken/Bob, Coinbase/Bob`): useful when, for example, the rule orders wallets by their balance of each asset. An asset without overrides uses the default fields;
* the columns of [linked exchanges](user_faq.md#how-to-link-the-two-sides-of-an-exchange) are optional: `exchange_out_asset` and `exchange_out_unique_id` go together, in `in_header`, `out_header` or both, and `withholding`, only in `in_header`, needs them;
* *`<...>`* must be substituted with user-provided values (e.g. *`<column_number>`* must be substituted with 0 for column A in the input spreadsheet, 1 for B, etc).
<pre>
[in_header]
timestamp = <em>&lt;column_number&gt;</em>
asset = <em>&lt;column_number&gt;</em>
exchange = <em>&lt;column_number&gt;</em>
holder = <em>&lt;column_number&gt;</em>
transaction_type = <em>&lt;column_number&gt;</em>
spot_price = <em>&lt;column_number&gt;</em>
crypto_in = <em>&lt;column_number&gt;</em>
crypto_fee = <em>&lt;column_number&gt;</em>
fiat_in_no_fee = <em>&lt;column_number&gt;</em>&#x1F537;
fiat_in_with_fee = <em>&lt;column_number&gt;</em>&#x1F537;
fiat_fee = <em>&lt;column_number&gt;</em>
unique_id = <em>&lt;column_number&gt;</em>&#x1F537;
notes = <em>&lt;column_number&gt;</em>&#x1F537;
exchange_out_asset = <em>&lt;column_number&gt;</em>&#x1F537;
exchange_out_unique_id = <em>&lt;column_number&gt;</em>&#x1F537;
withholding = <em>&lt;column_number&gt;</em>&#x1F537;

[out_header]
timestamp = <em>&lt;column_number&gt;</em>
asset = <em>&lt;column_number&gt;</em>
exchange = <em>&lt;column_number&gt;</em>
holder = <em>&lt;column_number&gt;</em>
transaction_type = <em>&lt;column_number&gt;</em>
spot_price = <em>&lt;column_number&gt;</em>
crypto_out_no_fee = <em>&lt;column_number&gt;</em>
crypto_fee = <em>&lt;column_number&gt;</em>
crypto_out_with_fee = <em>&lt;column_number&gt;</em>&#x1F537;
fiat_out_no_fee = <em>&lt;column_number&gt;</em>&#x1F537;
fiat_fee = <em>&lt;column_number&gt;</em>&#x1F537;
unique_id = <em>&lt;column_number&gt;</em>&#x1F537;
notes = <em>&lt;column_number&gt;</em>&#x1F537;
exchange_out_asset = <em>&lt;column_number&gt;</em>&#x1F537;
exchange_out_unique_id = <em>&lt;column_number&gt;</em>&#x1F537;

[intra_header]
timestamp = <em>&lt;column_number&gt;</em>
asset = <em>&lt;column_number&gt;</em>
from_exchange = <em>&lt;column_number&gt;</em>
from_holder = <em>&lt;column_number&gt;</em>
to_exchange = <em>&lt;column_number&gt;</em>
to_holder = <em>&lt;column_number&gt;</em>
spot_price = <em>&lt;column_number&gt;</em>&#x1F537;
crypto_sent = <em>&lt;column_number&gt;</em>
crypto_received = <em>&lt;column_number&gt;</em>
unique_id = <em>&lt;column_number&gt;</em>&#x1F537;
notes = <em>&lt;column_number&gt;</em>&#x1F537;

[general]
assets = <em>&lt;"asset_1_in_quotes"&gt;</em>, ...&#x1F537; <em>&lt;"asset_n_in_quotes"&gt;</em>&#x1F537;
exchanges = <em>&lt;"exchange_or_wallet_1_in_quotes"&gt;</em>, ...&#x1F537; <em>&lt;"exchange_or_wallet_n_in_quotes"&gt;</em>&#x1F537;
holders = <em>&lt;"holder_1_in_quotes"&gt;</em>, ...&#x1F537; <em>&lt;"holder_n_in_quotes"&gt;</em>&#x1F537;
generators&#x1F537; = <em>&lt;"generator_1_in_quotes"&gt;</em>, ...&#x1F537; <em>&lt;"generator_n_in_quotes"&gt;</em>&#x1F537;

[accounting_methods]&#x1F537;
<em>&lt;"from_year_1"&gt;</em> = <em>&lt;"accounting_method_1"&gt;</em>
...&#x1F537;
<em>&lt;"from_year_n"&gt;</em> = <em>&lt;"accounting_method_n"&gt;</em>&#x1F537;

[country.<em>&lt;country_code&gt;</em>]&#x1F537;
application_mode&#x1F537; = <em>&lt;universal_or_per_wallet&gt;</em>
timezone&#x1F537; = <em>&lt;IANA_time_zone&gt;</em>
unused_basis_allocation_method&#x1F537; = <em>&lt;accounting_method&gt;</em>
unused_basis_allocation_wallet_order&#x1F537; = <em>&lt;exchange_1/holder_1&gt;</em>, ...&#x1F537; <em>&lt;exchange_n/holder_n&gt;</em>&#x1F537;
unused_basis_allocation_method.<em>&lt;asset&gt;</em>&#x1F537; = <em>&lt;accounting_method&gt;</em>
unused_basis_allocation_wallet_order.<em>&lt;asset&gt;</em>&#x1F537; = <em>&lt;exchange_1/holder_1&gt;</em>, ...&#x1F537; <em>&lt;exchange_n/holder_n&gt;</em>&#x1F537;
</pre>
