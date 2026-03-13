args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 1) {
  stop("Usage: Rscript scripts/run_editr_single.R <analysis_dir>")
}

analysis_directory <- normalizePath(args[[1]], mustWork = TRUE)
jobs_csv <- file.path(analysis_directory, "jobs.csv")
global_file <- file.path(analysis_directory, "global.R")
qc_config_file <- file.path(analysis_directory, "qc_config.json")
output_dir <- file.path(analysis_directory, "output")

dir.create(output_dir, showWarnings = FALSE, recursive = TRUE)
source(global_file)

read_qc_config <- function(path) {
  defaults <- list(
    fillibens_fail = 0.85,
    fillibens_warn = 0.92,
    critical_value_warn = 20.0,
    critical_value_fail = 30.0,
    filtered_bases_warn = 80,
    filtered_bases_fail = 50,
    flank_window_size = 20,
    flank_purity_warn_threshold = 95.0,
    flank_purity_fail_threshold = 90.0,
    flank_purity_warn_fail_count = 3,
    flank_purity_warn_count = 10,
    flank_purity_fail_count = 16,
    flank_purity_warn_ratio = 0.30,
    flank_purity_fail_ratio = 0.45,
    parallel_enabled = 1,
    parallel_workers = 4
  )
  if (!file.exists(path)) {
    return(defaults)
  }

  lines <- readLines(path, warn = FALSE)
  for (line in lines) {
    match <- regexec('"([^"]+)"\\s*:\\s*([0-9.]+)', line)
    captures <- regmatches(line, match)[[1]]
    if (length(captures) == 3) {
      defaults[[captures[[2]]]] <- as.numeric(captures[[3]])
    }
  }
  defaults
}

jobs <- utils::read.csv(
  jobs_csv,
  stringsAsFactors = FALSE,
  check.names = FALSE,
  colClasses = "character"
)
qc_config <- read_qc_config(qc_config_file)

jobs$guide_sequence <- trimws(toupper(jobs$guide_sequence))
jobs$target_base <- trimws(toupper(jobs$target_base))
jobs$edited_base <- trimws(toupper(jobs$edited_base))
jobs$p_value <- suppressWarnings(as.numeric(jobs$p_value))

extract_target_metrics <- function(csv_file, target_base, edited_base, file_name) {
  data <- read.csv(csv_file, header = TRUE, stringsAsFactors = FALSE)
  row_indices <- which(strsplit(toupper(data$guide.seq %>% paste(collapse = "")), "")[[1]] == target_base)
  target_metric <- paste0(target_base, ".perc")
  edited_metric <- paste0(edited_base, ".perc")
  metric_labels <- c("A.perc", "C.perc", "G.perc", "T.perc")

  column_names <- c("Target_Base", "Edited_Base")
  for (row_index in row_indices) {
    position_prefix <- paste0("N", row_index)
    column_names <- c(
      column_names,
      paste0(position_prefix, "_", target_base, "_ref"),
      paste0(position_prefix, "_", edited_base, "_edit"),
      paste0(position_prefix, "_edit_rate"),
      paste0(position_prefix, "_non_target_edit_rate")
    )
    column_names <- c(column_names, paste0(position_prefix, "_", metric_labels))
  }
  column_names <- c(column_names, "Table_Name")

  row_result <- vector("list", length(column_names))
  names(row_result) <- column_names
  row_result[["Target_Base"]] <- target_base
  row_result[["Edited_Base"]] <- edited_base
  col_counter <- 3

  for (target_position in row_indices) {
    row_data <- data[data$guide.position == target_position, , drop = FALSE]
    ref_value <- if (nrow(row_data) == 0) NA_real_ else as.numeric(row_data[[target_metric]][1])
    edit_value <- if (nrow(row_data) == 0) NA_real_ else as.numeric(row_data[[edited_metric]][1])
    row_result[[col_counter]] <- ref_value
    row_result[[col_counter + 1]] <- edit_value
    row_result[[col_counter + 2]] <- edit_value
    row_result[[col_counter + 3]] <- if (is.na(ref_value)) NA_real_ else 100 - ref_value
    col_counter <- col_counter + 4
    for (metric_name in metric_labels) {
      row_result[[col_counter]] <- if (nrow(row_data) == 0) NA_real_ else as.numeric(row_data[[metric_name]][1])
      col_counter <- col_counter + 1
    }
  }

  row_result[[length(column_names)]] <- file_name
  as.data.frame(row_result, stringsAsFactors = FALSE)
}

build_summary_results <- function(raw_results) {
  edit_rate_cols <- names(raw_results)[grepl("^N[0-9]+_edit_rate$", names(raw_results))]
  if (length(edit_rate_cols) == 0) {
    return(data.frame(
      Table_Name = raw_results$Table_Name,
      Target_Base = raw_results$Target_Base,
      Edited_Base = raw_results$Edited_Base,
      Editable_Sites = 0,
      Max_Edit_Rate = NA_real_,
      Top_Position = NA_character_,
      Top_Position_Edit_Rate = NA_real_,
      Non_Target_Edit_Rate_at_Top_Position = NA_real_,
      stringsAsFactors = FALSE
    ))
  }

  summary_df <- data.frame(
    Table_Name = raw_results$Table_Name,
    Target_Base = raw_results$Target_Base,
    Edited_Base = raw_results$Edited_Base,
    Editable_Sites = length(edit_rate_cols),
    Max_Edit_Rate = NA_real_,
    Top_Position = NA_character_,
    Top_Position_Edit_Rate = NA_real_,
    Non_Target_Edit_Rate_at_Top_Position = NA_real_,
    stringsAsFactors = FALSE
  )

  for (i in seq_len(nrow(raw_results))) {
    rates <- suppressWarnings(as.numeric(raw_results[i, edit_rate_cols, drop = TRUE]))
    valid_rates <- rates[!is.na(rates)]
    if (length(valid_rates) == 0) {
      next
    }
    summary_df$Max_Edit_Rate[i] <- round(max(valid_rates), 2)
    max_index <- which.max(rates)
    top_edit_rate_col <- edit_rate_cols[max_index]
    top_position <- sub("^N([0-9]+)_edit_rate$", "\\1", top_edit_rate_col)
    top_non_target_col <- sub("_edit_rate$", "_non_target_edit_rate", top_edit_rate_col)
    summary_df$Top_Position[i] <- paste0(raw_results$Target_Base[i], top_position)
    summary_df$Top_Position_Edit_Rate[i] <- round(rates[max_index], 2)
    if (top_non_target_col %in% names(raw_results)) {
      summary_df$Non_Target_Edit_Rate_at_Top_Position[i] <- round(
        suppressWarnings(as.numeric(raw_results[i, top_non_target_col, drop = TRUE])),
        2
      )
    }
  }
  summary_df
}

compute_flank_purity <- function(sangs_filt, guide_coord) {
  purity_columns <- intersect(c("A.perc", "C.perc", "G.perc", "T.perc"), names(sangs_filt))
  if (length(purity_columns) != 4 || nrow(sangs_filt) == 0) {
    return(list(
      positions = 0,
      min_purity = NA_real_,
      mean_purity = NA_real_,
      low_purity_lt95 = NA_integer_,
      low_purity_lt90 = NA_integer_
    ))
  }

  flank_window <- suppressWarnings(as.integer(qc_config$flank_window_size))
  if (is.na(flank_window) || flank_window < 1) {
    flank_window <- 20
  }

  flank_rows <- sangs_filt[
    (sangs_filt$index >= (guide_coord$start - flank_window) & sangs_filt$index < guide_coord$start) |
      (sangs_filt$index > guide_coord$end & sangs_filt$index <= (guide_coord$end + flank_window)),
    ,
    drop = FALSE
  ]
  if (nrow(flank_rows) == 0) {
    return(list(
      positions = 0,
      min_purity = NA_real_,
      mean_purity = NA_real_,
      low_purity_lt95 = NA_integer_,
      low_purity_lt90 = NA_integer_
    ))
  }

  purity_matrix <- as.matrix(
    data.frame(lapply(flank_rows[, purity_columns, drop = FALSE], as.numeric), check.names = FALSE)
  )
  max_purity <- apply(purity_matrix, 1, max, na.rm = TRUE)

  list(
    positions = length(max_purity),
    min_purity = min(max_purity, na.rm = TRUE),
    mean_purity = mean(max_purity, na.rm = TRUE),
    low_purity_lt95 = sum(max_purity < qc_config$flank_purity_warn_threshold, na.rm = TRUE),
    low_purity_lt90 = sum(max_purity < qc_config$flank_purity_fail_threshold, na.rm = TRUE)
  )
}

classify_qc <- function(filtered_bases, min_fillibens, max_critical_value, editable_sites, flank_purity) {
  reasons <- character()
  notes <- character()

  if (is.na(filtered_bases) || filtered_bases < qc_config$filtered_bases_fail) {
    reasons <- c(reasons, sprintf("有效碱基过少(%s)", filtered_bases))
  } else if (filtered_bases < qc_config$filtered_bases_warn) {
    reasons <- c(reasons, sprintf("有效碱基偏少(%s)", filtered_bases))
  }

  if (is.na(min_fillibens) || min_fillibens < qc_config$fillibens_fail) {
    reasons <- c(reasons, sprintf("模型拟合较差(%.3f)", min_fillibens))
  } else if (min_fillibens < qc_config$fillibens_warn) {
    notes <- c(notes, sprintf("模型拟合一般(%.3f)", min_fillibens))
  }

  if (is.na(editable_sites) || editable_sites < 1) {
    reasons <- c(reasons, "sgRNA 区域未找到可统计目标碱基")
  }

  if (is.na(flank_purity$positions) || flank_purity$positions == 0) {
    reasons <- c(reasons, "未能提取 sgRNA 上下游噪声窗口")
  } else {
    warn_ratio <- flank_purity$low_purity_lt95 / flank_purity$positions
    fail_ratio <- flank_purity$low_purity_lt90 / flank_purity$positions

    if (flank_purity$low_purity_lt95 >= qc_config$flank_purity_warn_count) {
      notes <- c(
        notes,
        sprintf(
          "sgRNA 上下游窗口中有 %d/%d 个位点峰纯度低于%.0f%%",
          flank_purity$low_purity_lt95,
          flank_purity$positions,
          qc_config$flank_purity_warn_threshold
        )
      )
    }

    if (
      flank_purity$low_purity_lt90 >= qc_config$flank_purity_fail_count ||
      fail_ratio >= qc_config$flank_purity_fail_ratio
    ) {
      reasons <- c(
        reasons,
        sprintf(
          "sgRNA 上下游窗口杂峰明显(低于%.0f%%的位点 %d/%d)",
          qc_config$flank_purity_fail_threshold,
          flank_purity$low_purity_lt90,
          flank_purity$positions
        )
      )
    } else if (
      flank_purity$low_purity_lt90 >= qc_config$flank_purity_warn_fail_count ||
      warn_ratio >= qc_config$flank_purity_warn_ratio
    ) {
      reasons <- c(
        reasons,
        sprintf(
          "sgRNA 上下游窗口存在少量杂峰(低于%.0f%%的位点 %d/%d)",
          qc_config$flank_purity_fail_threshold,
          flank_purity$low_purity_lt90,
          flank_purity$positions
        )
      )
    }
  }

  if (!is.na(max_critical_value) && max_critical_value > qc_config$critical_value_fail) {
    notes <- c(notes, sprintf("统计噪声阈值较高(%.2f)", max_critical_value))
  } else if (!is.na(max_critical_value) && max_critical_value > qc_config$critical_value_warn) {
    notes <- c(notes, sprintf("统计噪声阈值偏高(%.2f)", max_critical_value))
  }

  fail_patterns <- c("有效碱基过少", "模型拟合较差", "未找到可统计目标碱基", "未能提取 sgRNA 上下游噪声窗口", "杂峰明显")
  has_fail <- any(vapply(fail_patterns, function(pattern) any(grepl(pattern, reasons, fixed = TRUE)), logical(1)))
  if (has_fail) {
    return(list(
      status = "FAIL",
      message = paste(c("建议复测或更换引物/方向", reasons, notes), collapse = "; ")
    ))
  }
  if (length(reasons) > 0) {
    return(list(
      status = "WARN",
      message = paste(c("结果可参考，但建议人工复核", reasons, notes), collapse = "; ")
    ))
  }
  if (length(notes) > 0) {
    return(list(status = "PASS", message = paste(notes, collapse = "; ")))
  }
  list(status = "PASS", message = "")
}

analyze_single <- function(job_row) {
  tryCatch({
    ab1_path <- file.path(analysis_directory, "files", job_row$sample_file)
    output_file <- file.path(output_dir, paste0(job_row$sample_name, "_raw.csv"))

    input.seq <- readsangerseq(ab1_path)
    input.basecalls <- makeBaseCalls(input.seq)
    input.peakampmatrix <- peakAmpMatrix(input.basecalls)
    sangs <- CreateSangs(input.peakampmatrix, input.basecalls)
    sangs.filt <- sangs %>% dplyr::filter(index > 20)
    peakTotAreaCutoff <- mean(sangs.filt$Tot.area) / 10
    sangs.filt <- sangs.filt %>% dplyr::filter(Tot.area > peakTotAreaCutoff)
    filt.sequence <- sangs.filt$base.call %>% paste(collapse = "") %>% DNAString()

    guide.coord <- GetGuideMatch(DNAString(job_row$guide_sequence), filt.sequence)
    null.m.params <- GetNullDistModel(sangs.filt, guide.coord)
    getEditing(ab1_path, job_row$guide_sequence, outputF = output_file)
    raw_data <- read.csv(output_file, header = TRUE, stringsAsFactors = FALSE)

    raw_results <- extract_target_metrics(output_file, job_row$target_base, job_row$edited_base, job_row$sample_name)
    summary_results <- build_summary_results(raw_results)
    summary_results$sample_name <- job_row$sample_name
    summary_results$reaction_id <- job_row$reaction_id
    summary_results$reaction_no <- job_row$reaction_no
    summary_results$primer_name <- job_row$primer_name
    flank_purity <- compute_flank_purity(sangs.filt, guide.coord)

    fillibens <- unlist(lapply(null.m.params, function(x) x$fillibens))
    critical_values <- c(
      qZAGA(job_row$p_value, mu = null.m.params$t$mu, sigma = null.m.params$t$sigma, nu = null.m.params$t$nu, lower.tail = FALSE),
      qZAGA(job_row$p_value, mu = null.m.params$c$mu, sigma = null.m.params$c$sigma, nu = null.m.params$c$nu, lower.tail = FALSE),
      qZAGA(job_row$p_value, mu = null.m.params$g$mu, sigma = null.m.params$g$sigma, nu = null.m.params$g$nu, lower.tail = FALSE),
      qZAGA(job_row$p_value, mu = null.m.params$a$mu, sigma = null.m.params$a$sigma, nu = null.m.params$a$nu, lower.tail = FALSE)
    )
    editable_sites <- if (nrow(summary_results) == 0) 0 else suppressWarnings(as.integer(summary_results$Editable_Sites[[1]]))
    qc_eval <- classify_qc(
      filtered_bases = nrow(sangs.filt),
      min_fillibens = min(fillibens),
      max_critical_value = max(critical_values),
      editable_sites = editable_sites,
      flank_purity = flank_purity
    )

    list(
      raw_results = raw_results,
      summary_results = summary_results,
      qc = data.frame(
        sample_name = job_row$sample_name,
        reaction_id = job_row$reaction_id,
        primer_name = job_row$primer_name,
        qc_status = qc_eval$status,
        qc_message = qc_eval$message,
        matched_orientation = guide.coord$match,
        filtered_bases = nrow(sangs.filt),
        min_fillibens = min(fillibens),
        max_critical_value = max(critical_values),
        guide_positions = flank_purity$positions,
        guide_min_purity = flank_purity$min_purity,
        guide_mean_purity = flank_purity$mean_purity,
        guide_low_purity_lt95 = flank_purity$low_purity_lt95,
        guide_low_purity_lt90 = flank_purity$low_purity_lt90,
        stringsAsFactors = FALSE
      )
    )
  }, error = function(e) {
    list(
      raw_results = data.frame(),
      summary_results = data.frame(),
      qc = data.frame(
        sample_name = job_row$sample_name,
        reaction_id = job_row$reaction_id,
        primer_name = job_row$primer_name,
        qc_status = "FAIL",
        qc_message = paste("建议复测或更换引物/方向:", conditionMessage(e)),
        matched_orientation = NA_character_,
        filtered_bases = NA_integer_,
        min_fillibens = NA_real_,
        max_critical_value = NA_real_,
        guide_positions = NA_integer_,
        guide_min_purity = NA_real_,
        guide_mean_purity = NA_real_,
        guide_low_purity_lt95 = NA_integer_,
        guide_low_purity_lt90 = NA_integer_,
        stringsAsFactors = FALSE
      )
    )
  })
}

detect_parallel_workers <- function(job_count) {
  configured <- suppressWarnings(as.integer(qc_config$parallel_workers))
  if (is.na(configured) || configured < 1) {
    configured <- 1
  }
  if (is.na(qc_config$parallel_enabled) || qc_config$parallel_enabled < 1 || job_count < 2 || configured < 2) {
    return(1)
  }

  available <- suppressWarnings(parallel::detectCores(logical = TRUE))
  if (is.na(available) || available < 1) {
    return(max(1, min(job_count, configured)))
  }

  headroom <- if (available >= 2) available - 1 else 1
  max(1, min(job_count, configured, headroom))
}

worker_count <- detect_parallel_workers(nrow(jobs))
if (worker_count > 1 && .Platform$OS.type != "windows") {
  message(sprintf("Running EditR analysis with %d parallel workers", worker_count))
  results <- parallel::mclapply(
    seq_len(nrow(jobs)),
    function(i) analyze_single(jobs[i, ]),
    mc.cores = worker_count
  )
} else {
  if (worker_count > 1) {
    message("Parallel execution requested but unsupported on this platform, falling back to sequential mode")
  } else {
    message("Running EditR analysis sequentially")
  }
  results <- lapply(seq_len(nrow(jobs)), function(i) analyze_single(jobs[i, ]))
}

raw_tbl <- dplyr::bind_rows(lapply(results, `[[`, "raw_results"))
summary_tbl <- dplyr::bind_rows(lapply(results, `[[`, "summary_results"))
qc_tbl <- dplyr::bind_rows(lapply(results, `[[`, "qc"))

utils::write.csv(raw_tbl, file.path(output_dir, "raw_results.csv"), row.names = FALSE)
utils::write.csv(summary_tbl, file.path(output_dir, "summary_results.csv"), row.names = FALSE)
utils::write.csv(qc_tbl, file.path(output_dir, "qc_results.csv"), row.names = FALSE)

message(sprintf("EditR single-run analysis completed: %s", analysis_directory))
