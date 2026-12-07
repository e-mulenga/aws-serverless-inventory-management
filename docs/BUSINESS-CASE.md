# Business case

## Problem
Small shops track stock in notebooks, messages and spreadsheets. Nobody notices what is running low, nothing shows what is already on the shelf, and every manual count adds errors. The original Smart Inventory Assistant proved a serverless answer, but it had no sign-in, an open API, one shared table for everyone, stock updates that could race, and alerts that fired on every sale below the threshold.

## Outcome
A signed-in inventory app where each shop sees only its own products, stock cannot go negative or be oversold by two sales at once, every stock level has an auditable movement behind it, and the owner is told once when an item crosses its low-stock threshold. It runs inside the Landing Zone and deploys to dev, test and prod from one repository.

## Value
| Area | Result |
|---|---|
| Stock accuracy | Atomic update with an optimistic lock and one movement record per change |
| Alerting | One e-mail when an item crosses its threshold, with a dead-letter queue and alarm for anything that cannot be delivered |
| Security | Sign-in at the load balancer, per-shop partitions, least-privilege roles, no open API |
| Cost | Pay-per-request table and functions; one small Fargate task per environment |
| Reuse | The Landing Zone supplies network, certificate, DNS, registry, keys and pipeline identity |

## Cost drivers
The Fargate task, the load balancer and the interface endpoints are the fixed cost. Lambda, DynamoDB, SNS and SQS scale with use and are close to zero for one shop. See [finops-and-kms.md](finops-and-kms.md).
