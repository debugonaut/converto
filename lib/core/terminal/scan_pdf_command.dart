import 'dart:io';

import 'package:args/command_runner.dart';
import 'package:path/path.dart' as p;

import '../../models/gui/tool_definition.dart';
import '../../models/scan_options.dart';
import '../../services/gui/gui_executor.dart';
import '../../services/storage_service.dart';
import 'input_parser.dart';
import 'terminal_ui.dart';

class ScanPdfCommand extends Command<void> {
  @override
  final name = 'scan-pdf';
  @override
  final description = 'Create one image-only PDF from ordered input files.';

  ScanPdfCommand() {
    argParser
      ..addOption('output', abbr: 'o', help: 'Output PDF path')
      ..addOption(
        'mode',
        allowed: ['grayscale', 'color', 'black-and-white'],
        defaultsTo: 'grayscale',
        help: 'Scan appearance',
      )
      ..addOption('contrast', defaultsTo: '120', help: 'Contrast (50–300%)')
      ..addOption('brightness', defaultsTo: '0', help: 'Brightness (-50–50%)')
      ..addOption(
        'threshold',
        defaultsTo: '60',
        help: 'Black and white cutoff (10–90%)',
      )
      ..addOption(
        'dpi',
        allowed: ['150', '200', '300'],
        defaultsTo: '150',
        help: 'Export resolution',
      );
  }

  static Future<void> invoke(List<String> args) async {
    final runner = CommandRunner<void>('converto', 'Converto')
      ..addCommand(ScanPdfCommand());
    await runner.run(['scan-pdf', ...args]);
  }

  @override
  Future<void> run() async {
    final args = argResults!;
    if (args.rest.isEmpty) {
      throw UsageException('Provide at least one file to scan.', usage);
    }

    double fraction(String name) {
      final value = double.tryParse(args.option(name)!);
      if (value == null || !value.isFinite) {
        throw UsageException('Enter a valid $name percentage.', usage);
      }
      return value / 100;
    }

    final options = <String, Object>{
      'scanMode': switch (args.option('mode')!) {
        'black-and-white' => 'blackAndWhite',
        final mode => mode,
      },
      'contrast': fraction('contrast'),
      'brightness': fraction('brightness'),
      'threshold': fraction('threshold'),
      'dpi': args.option('dpi')!,
    };
    try {
      ScanOptions.fromMap(options);
    } on ArgumentError catch (error) {
      throw UsageException(error.message.toString(), usage);
    }

    final rawOutput = args.option('output');
    final output = rawOutput == null
        ? null
        : TerminalInputParser.normalizePath(rawOutput);
    if (output != null && p.extension(output).toLowerCase() != '.pdf') {
      throw UsageException('The output path must end in .pdf.', usage);
    }

    final result = await GuiExecutor.run(
      GuiRequest(
        tool: ToolId.scanPdf,
        paths: args.rest.map(TerminalInputParser.normalizePath).toList(),
        outputDirectory: output == null
            ? (await StorageService().getOutputDirectory()).path
            : p.dirname(output),
        outputName: output == null ? null : p.basename(output),
        options: options,
      ),
    );
    stdout.writeln(
      '  ${TerminalUI.style('Saved:', TerminalUI.gray)} ${result.outputs.single}',
    );
  }
}
