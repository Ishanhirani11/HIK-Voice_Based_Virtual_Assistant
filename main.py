"""
HIK AI — Main Entry Point

Bootstraps the orchestrator and starts the async event loop.
Run this file to start HIK:

    python main.py
    python main.py --debug    (verbose logging)
"""

import asyncio
import sys
import argparse


def main() -> None:
    """Parse args and start HIK."""
    parser = argparse.ArgumentParser(description="HIK AI — Autonomous Assistant")
    parser.add_argument(
        "--debug", action="store_true",
        help="Enable debug logging (verbose)",
    )
    parser.add_argument(
        "--no-voice", action="store_true",
        help="Start without voice (text-only mode, for testing)",
    )
    args = parser.parse_args()

    # Set up production logging
    from hik_core.logger import setup_logging
    setup_logging(debug=args.debug, log_to_file=True)

    import structlog
    logger = structlog.get_logger(__name__)

    # Check Python version
    if sys.version_info < (3, 11):
        print("❌ HIK AI requires Python 3.11 or higher.")
        sys.exit(1)

    # Check Ollama
    _check_ollama(logger)

    print("Starting HIK AI...")

    try:
        asyncio.run(_run(args, logger))
    except KeyboardInterrupt:
        print("\n👋 HIK terminated.")


async def _run(args, logger) -> None:
    """Initialize and run the orchestrator."""
    from hik_core.orchestrator import Orchestrator

    orchestrator = Orchestrator()

    try:
        await orchestrator.start()
    except KeyboardInterrupt:
        logger.info("main.interrupted")
    except Exception as e:
        logger.error("main.fatal_error", error=str(e), exc_info=True)
    finally:
        await orchestrator.shutdown()


def _check_ollama(logger) -> None:
    """Verify Ollama is running and the model is available."""
    try:
        import ollama as ollama_client
        models = ollama_client.list()
        model_names = [m.get("name", m.get("model", "")) for m in models.get("models", [])]

        from hik_core.config import config
        target_model = config.llm.primary_model

        if not any(target_model in name for name in model_names):
            print(f"⚠️  Model '{target_model}' not found in Ollama.")
            print(f"   Available models: {', '.join(model_names) or 'none'}")
            print(f"   Run: ollama pull {target_model}")
            print()
        else:
            logger.info("main.ollama_ready", model=target_model)

    except Exception as e:
        print(f"⚠️  Cannot connect to Ollama: {e}")
        print("   Make sure Ollama is running: https://ollama.com")
        print()


if __name__ == "__main__":
    main()
