"""Command line entrypoint for the Transcontract translator."""

import argparse

from translator_app.pipeline import run_pipeline


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Translate DOCX into a bilingual English/Chinese DOCX.")
    parser.add_argument("--input", required=True, help="Input .docx path")
    parser.add_argument("--glossary", required=True, help="Glossary .xlsx path")
    parser.add_argument("--output", required=True, help="Output .docx path")
    parser.add_argument("--provider", default="qwen", choices=["qwen", "openai", "claudecode", "mock"])
    parser.add_argument("--protocol", default=None, help="Provider protocol override")
    parser.add_argument("--runs-dir", default="runs", help="Run artifact root directory")
    parser.add_argument("--resume", default=None, help="Resume an existing run id")
    parser.add_argument("--from-stage", default=None, help="Re-run from a specific stage")
    parser.add_argument("--max-segments", type=int, default=None, help="Limit translated segments for smoke runs")
    parser.add_argument(
        "--layout",
        default="column",
        choices=["column", "aligned-table", "mixed-bilingual"],
        help=(
            "Primary --output layout. column keeps the sample-like 1x2 delivery view; "
            "aligned-table writes one source paragraph per row; mixed-bilingual is a POC "
            "layout that translates each paragraph by its own language while keeping left "
            "English and right Chinese. Each run still writes both delivery and review "
            "variants under 07_output/."
        ),
    )
    parser.add_argument(
        "--term-mode",
        default="prior",
        choices=["prior", "posterior"],
        help=(
            "Term handling mode. prior (default): inject glossary terms into LLM prompt before translation. "
            "posterior: free translation first, then LLM-assisted term alignment as a second pass."
        ),
    )
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    run = run_pipeline(
        input_docx=args.input,
        glossary_xlsx=args.glossary,
        output_docx=args.output,
        provider=args.provider,
        protocol=args.protocol,
        runs_dir=args.runs_dir,
        resume=args.resume,
        from_stage=args.from_stage,
        max_segments=args.max_segments,
        layout=args.layout,
        term_mode=args.term_mode,
    )
    print(f"run_id={run.run_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
