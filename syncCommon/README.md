# syncCommon

Package `sync_common`, shared by the scan pipeline Lambdas (`jobOrchestrator/`, `olxScraper/`, `listingPublisher/`). Each project installs it as an editable path dependency (`Pipfile`) and its Dockerfile copies it into the image, so the image build context is the repository root.

| Module                | Content                                                                 |
| --------------------- | ----------------------------------------------------------------------- |
| `messages.py`         | The queue messages (one dataclass each), JSON on the wire, `parse_message` |
| `queues.py`           | `SqsSender` (single and batched sends), `handle_sqs_event` (partial batch response) |
| `listing_api_client.py` | Listings API client: listings, searches, scan job progress (retries, circuit breaker) |
| `cognito_token.py`    | Cognito client credentials token                                        |
| `settings.py`         | Builds the API client from env variables                                |
| `local_sqs_worker.py` | Local only: runs a handler against a LocalStack queue, like an event source mapping |
| `local_send_scan.py`  | Local only: puts a `ScanRequested` on the orchestrator queue (`quickSync`) |

A message shape changes here only, so producer and consumer change together. Tests run in jobOrchestrator's environment:

```
cd jobOrchestrator
pipenv run pytest -q ../syncCommon/tests --rootdir ../syncCommon
```
